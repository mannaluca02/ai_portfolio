"""
Rate Limiting Middleware
Simple in-memory rate limiter for API endpoints
"""
import hmac
import logging
from collections import defaultdict
from datetime import datetime, timedelta

from fastapi import HTTPException, Request, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.config import settings

logger = logging.getLogger(__name__)

# Whose address is unknown or cannot be believed counts together under this key.
SHARED_COUNTER = "shared"


class RateLimitExceeded(HTTPException):
    """Custom exception for rate limit exceeded"""
    def __init__(self, retry_after: int):
        super().__init__(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "error": "RateLimitExceeded",
                "message": "Rate limit exceeded. Please try again later.",
                "retry_after": retry_after
            }
        )


class RateLimiterMiddleware(BaseHTTPMiddleware):
    """
    Rate limiting middleware

    Implements a simple token bucket algorithm:
    - Each IP gets a certain number of tokens per time window
    - Each request consumes one token
    - Tokens refill at a constant rate
    """

    def __init__(
        self,
        app,
        requests_per_minute: int = 60,
        burst_size: int = 10
    ):
        """
        Initialize rate limiter

        Args:
            app: FastAPI application
            requests_per_minute: Maximum requests per minute
            burst_size: Maximum burst size (tokens bucket size)
        """
        super().__init__(app)
        self.requests_per_minute = requests_per_minute
        self.burst_size = burst_size
        self.refill_rate = requests_per_minute / 60.0  # Tokens per second

        # Storage: {ip: (tokens, last_refill_time)}
        self.buckets: dict[str, tuple[float, datetime]] = defaultdict(
            lambda: (float(burst_size), datetime.now().astimezone())
        )

        logger.info(
            f"Rate limiter initialized: {requests_per_minute} req/min, "
            f"burst: {burst_size}"
        )

    async def dispatch(self, request: Request, call_next):
        """Process request with rate limiting"""

        # Skip rate limiting for health check, docs, and data endpoints (not chat)
        skip_paths = [
            "/api/health", "/", "/docs", "/redoc", "/openapi.json",
            "/api/contact-info", "/api/social-links", "/api/work-experiences",
            "/api/projects", "/api/skills", "/api/certificates", "/api/education"
        ]
        if request.url.path in skip_paths:
            return await call_next(request)

        # Get client IP
        client_ip = self._get_client_ip(request)

        # Check rate limit
        if not self._check_rate_limit(client_ip):
            logger.warning(f"Rate limit exceeded for IP: {client_ip}")
            raise RateLimitExceeded(retry_after=60)

        # Continue processing
        response = await call_next(request)

        # Add rate limit headers
        tokens, _ = self.buckets[client_ip]
        response.headers["X-RateLimit-Limit"] = str(self.requests_per_minute)
        response.headers["X-RateLimit-Remaining"] = str(int(tokens))

        return response

    def _check_rate_limit(self, client_ip: str) -> bool:
        """
        Check if request is allowed based on rate limit

        Args:
            client_ip: Client IP address

        Returns:
            bool: True if request is allowed, False otherwise
        """
        now = datetime.now().astimezone()
        tokens, last_refill = self.buckets[client_ip]

        # Calculate tokens to add based on time passed
        time_passed = (now - last_refill).total_seconds()
        tokens_to_add = time_passed * self.refill_rate

        # Refill tokens (up to burst_size)
        tokens = min(self.burst_size, tokens + tokens_to_add)

        # Check if we have enough tokens
        if tokens < 1.0:
            return False

        # Consume one token
        tokens -= 1.0

        # Update bucket
        self.buckets[client_ip] = (tokens, now)

        return True

    def _get_client_ip(self, request: Request) -> str:
        """
        Get client IP address from request

        Args:
            request: FastAPI request

        Returns:
            str: Client IP address
        """
        # Check X-Forwarded-For header (for proxies)
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            return forwarded.split(",")[0].strip()

        # Check X-Real-IP header
        real_ip = request.headers.get("X-Real-IP")
        if real_ip:
            return real_ip

        # Fallback to direct IP
        return request.client.host if request.client else "unknown"

    def cleanup_old_entries(self, max_age_hours: int = 24):
        """
        Cleanup old entries from buckets

        Args:
            max_age_hours: Maximum age in hours before cleanup
        """
        now = datetime.now().astimezone()
        cutoff = now - timedelta(hours=max_age_hours)

        old_ips = [
            ip for ip, (_, last_refill) in self.buckets.items()
            if last_refill < cutoff
        ]

        for ip in old_ips:
            del self.buckets[ip]

        if old_ips:
            logger.info(f"Cleaned up {len(old_ips)} old rate limit entries")


# Path-specific rate limits
class PathBasedRateLimiter(RateLimiterMiddleware):
    """
    Rate limiter with different limits for different paths
    """

    def __init__(self, app, limits: dict[str, tuple[int, int]]):
        """
        Initialize path-based rate limiter

        Args:
            app: FastAPI application
            limits: Dict mapping path prefixes to (requests_per_minute, burst_size)
        """
        super().__init__(app)
        self.limits = limits

    async def dispatch(self, request: Request, call_next):
        """Process request with path-specific rate limiting"""

        # Skip rate limiting for health check, docs, and data endpoints (not chat)
        skip_paths = [
            "/api/health", "/", "/docs", "/redoc", "/openapi.json",
            "/api/contact-info", "/api/social-links", "/api/work-experiences",
            "/api/projects", "/api/skills", "/api/certificates", "/api/education"
        ]
        if request.url.path in skip_paths:
            return await call_next(request)

        # Get path-specific limits
        path = request.url.path
        for prefix, (rpm, burst) in self.limits.items():
            if path.startswith(prefix):
                self.requests_per_minute = rpm
                self.burst_size = burst
                self.refill_rate = rpm / 60.0
                break

        # Use parent dispatch
        return await super().dispatch(request, call_next)


class DailyMonthlyRateLimiter(BaseHTTPMiddleware):
    """
    Advanced rate limiter with daily and monthly limits per IP and mode.

    Tracks requests per IP per chat mode with both daily and monthly caps, and a
    daily cap for all visitors together where a mode has one.
    Resets counters automatically at the start of each day/month.
    """

    def __init__(
        self,
        app,
        mode_limits: dict[str, dict[str, int]]
    ):
        """
        Initialize daily/monthly rate limiter

        Args:
            app: FastAPI application
            mode_limits: Dict mapping mode to {'daily': N, 'monthly': M} per IP and,
                optionally, 'total_daily' for all visitors together
                Example: {
                    'natural': {'daily': 50, 'monthly': 400, 'total_daily': 500},
                    'listen': {'daily': 40, 'monthly': 200}
                }
        """
        super().__init__(app)
        self.mode_limits = mode_limits

        # Storage structure: {ip: {mode: {'daily': {...}, 'monthly': {...}}}}
        # Each period has: {'count': int, 'reset_time': datetime}
        self.usage: dict[str, dict[str, dict[str, dict]]] = defaultdict(
            lambda: defaultdict(lambda: {
                'daily': {'count': 0, 'reset_time': self._get_next_day_reset()},
                'monthly': {'count': 0, 'reset_time': self._get_next_month_reset()}
            })
        )

        # {mode: {'count': int, 'reset_time': datetime}}
        self.totals: dict[str, dict] = {}
        self.next_cleanup = self._get_next_day_reset()

        logger.info(f"Daily/Monthly rate limiter initialized with limits: {mode_limits}")
        if not settings.CHAT_PROXY_SECRET:
            logger.warning("CHAT_PROXY_SECRET is not set, so all visitors share one counter")

    def _get_next_day_reset(self) -> datetime:
        """Get the next day reset time (midnight)"""
        now = datetime.now().astimezone()
        next_day = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        return next_day

    def _get_next_month_reset(self) -> datetime:
        """Get the next month reset time (first day of next month)"""
        now = datetime.now().astimezone()
        if now.month == 12:
            next_month = now.replace(year=now.year + 1, month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        else:
            next_month = now.replace(month=now.month + 1, day=1, hour=0, minute=0, second=0, microsecond=0)
        return next_month

    async def dispatch(self, request: Request, call_next):
        """Process request with daily/monthly rate limiting"""

        # Every request passes here, so the daily health check alone keeps the promise
        # of the privacy page to forget addresses.
        if datetime.now().astimezone() >= self.next_cleanup:
            self.cleanup_old_entries()
            self.next_cleanup = self._get_next_day_reset()

        # Not request.url.path: that one is built from the Host header, which the caller chooses.
        path = request.scope["path"]

        # Skip rate limiting for non-chat endpoints
        skip_paths = [
            "/api/health", "/", "/docs", "/redoc", "/openapi.json",
            "/api/contact-info", "/api/social-links", "/api/work-experiences",
            "/api/projects", "/api/skills", "/api/certificates", "/api/education",
            "/api/chat/modes"  # Allow mode info endpoint
        ]
        if path in skip_paths:
            return await call_next(request)

        # Only apply to chat endpoint
        if not path.startswith("/api/chat"):
            return await call_next(request)

        # Get client IP
        client_ip = self._get_client_ip(request)

        # Determine mode from request body (need to read and restore body)
        mode = await self._extract_mode_from_request(request)

        # Check rate limits
        if not self._check_rate_limit(client_ip, mode):
            daily_limit = self.mode_limits.get(mode, {}).get('daily', 0)
            monthly_limit = self.mode_limits.get(mode, {}).get('monthly', 0)

            usage = self.usage[client_ip][mode]
            resets = [usage[period]['reset_time'] for period in ('daily', 'monthly')
                      if usage[period]['count'] >= self.mode_limits[mode][period]]
            reset = max(resets, default=self._total(mode)['reset_time'])
            retry_after = max(1, int((reset - datetime.now().astimezone()).total_seconds()) + 1)
            # Middleware sits outside FastAPI's HTTPException handler.
            return JSONResponse(
                {"error": "RateLimitExceeded", "message": "Chat limit reached.",
                 "retry_after": retry_after}, status_code=429,
                headers={"Retry-After": str(retry_after),
                         "X-RateLimit-Daily-Limit": str(daily_limit),
                         "X-RateLimit-Monthly-Limit": str(monthly_limit),
                         "X-RateLimit-Daily-Remaining": str(max(0, daily_limit - usage['daily']['count'])),
                         "X-RateLimit-Monthly-Remaining": str(max(0, monthly_limit - usage['monthly']['count']))},
            )

        # Process request
        response = await call_next(request)

        # Add rate limit headers
        usage = self.usage[client_ip][mode]
        daily_remaining = self.mode_limits[mode]['daily'] - usage['daily']['count']
        monthly_remaining = self.mode_limits[mode]['monthly'] - usage['monthly']['count']

        response.headers["X-RateLimit-Daily-Limit"] = str(self.mode_limits[mode]['daily'])
        response.headers["X-RateLimit-Daily-Remaining"] = str(max(0, daily_remaining))
        response.headers["X-RateLimit-Monthly-Limit"] = str(self.mode_limits[mode]['monthly'])
        response.headers["X-RateLimit-Monthly-Remaining"] = str(max(0, monthly_remaining))

        return response

    async def _extract_mode_from_request(self, request: Request) -> str:
        """Extract mode from request body"""
        try:
            # Read body
            body = await request.body()

            # Parse JSON
            import json
            data = json.loads(body) if body else {}
            mode = data.get('mode', 'natural')  # Default to natural

            # Starlette caches request.body() for downstream consumers. Account
            # invalid modes as natural; the unchanged body will receive HTTP 422.
            return mode if isinstance(mode, str) and mode in self.mode_limits else 'natural'
        except Exception as e:
            logger.warning(f"Failed to extract mode from request: {e}", exc_info=True)
            return 'natural'  # Default to natural on error

    def _total(self, mode: str) -> dict:
        """What all visitors together have asked today in this mode"""
        total = self.totals.get(mode)
        if total is None or datetime.now().astimezone() >= total['reset_time']:
            total = self.totals[mode] = {'count': 0, 'reset_time': self._get_next_day_reset()}
        return total

    def _check_rate_limit(self, client_ip: str, mode: str) -> bool:
        """
        Check if request is allowed based on daily and monthly limits

        The log never names the visitor: it outlives the counters in memory.

        Args:
            client_ip: Client IP address
            mode: Chat mode (natural or listen)

        Returns:
            bool: True if request is allowed, False otherwise
        """
        now = datetime.now().astimezone()

        # Get or initialize usage for this IP/mode
        if mode not in self.usage[client_ip]:
            self.usage[client_ip][mode] = {
                'daily': {'count': 0, 'reset_time': self._get_next_day_reset()},
                'monthly': {'count': 0, 'reset_time': self._get_next_month_reset()}
            }

        usage = self.usage[client_ip][mode]

        # Reset daily counter if needed
        if now >= usage['daily']['reset_time']:
            usage['daily'] = {'count': 0, 'reset_time': self._get_next_day_reset()}

        # Reset monthly counter if needed
        if now >= usage['monthly']['reset_time']:
            usage['monthly'] = {'count': 0, 'reset_time': self._get_next_month_reset()}

        # Check limits
        if mode not in self.mode_limits:
            logger.warning(f"No rate limits configured for mode: {mode}")
            return True  # Allow if no limits configured

        daily_limit = self.mode_limits[mode]['daily']
        monthly_limit = self.mode_limits[mode]['monthly']

        # Check if either limit is exceeded
        if usage['daily']['count'] >= daily_limit:
            logger.info(f"A visitor reached the daily limit in {mode} mode: {daily_limit}")
            return False

        if usage['monthly']['count'] >= monthly_limit:
            logger.info(f"A visitor reached the monthly limit in {mode} mode: {monthly_limit}")
            return False

        total = self._total(mode)
        total_limit = self.mode_limits[mode].get('total_daily')
        if total_limit is not None and total['count'] >= total_limit:
            logger.warning(f"All visitors together reached the daily limit in {mode} mode: {total_limit}")
            return False

        # Increment counters
        total['count'] += 1
        usage['daily']['count'] += 1
        usage['monthly']['count'] += 1

        logger.debug(
            f"Rate limit check passed in {mode} mode. "
            f"Daily: {usage['daily']['count']}/{daily_limit}, "
            f"Monthly: {usage['monthly']['count']}/{monthly_limit}"
        )

        return True

    def _get_client_ip(self, request: Request) -> str:
        """
        Get the address of the visitor, or the shared counter

        This backend is public, and anybody can call it with any header. Only the
        Next.js proxy (frontend/app/api/chat/route.ts) knows the secret, and Vercel
        tells it who the visitor is. Whoever calls without it gets no counter of
        their own, because otherwise a new made-up address would be a new limit.

        Args:
            request: FastAPI request

        Returns:
            str: Client IP address
        """
        # A value pasted into a dashboard easily ends with a line break.
        expected = settings.CHAT_PROXY_SECRET.strip()
        if not expected:
            return SHARED_COUNTER
        given = request.headers.get("X-Chat-Proxy-Secret", "")
        # As bytes, because comparing text fails for anything but ASCII.
        if not hmac.compare_digest(given.encode(), expected.encode()):
            logger.warning("X-Chat-Proxy-Secret is missing or wrong. "
                           "CHAT_PROXY_SECRET has to be the same in Vercel and here")
            return SHARED_COUNTER
        return request.headers.get("X-Chat-Visitor-IP") or SHARED_COUNTER

    def cleanup_old_entries(self):
        """Forget every IP whose month is over"""
        now = datetime.now().astimezone()
        old_ips = [
            ip for ip, modes in self.usage.items()
            if all(usage['monthly']['reset_time'] <= now for usage in modes.values())
        ]

        for ip in old_ips:
            del self.usage[ip]

        if old_ips:
            logger.info(f"Cleaned up {len(old_ips)} old rate limit entries")

    def get_usage_stats(self, client_ip: str) -> dict[str, dict]:
        """
        Get usage statistics for a specific IP

        Args:
            client_ip: Client IP address

        Returns:
            Dict with usage stats per mode
        """
        if client_ip not in self.usage:
            return {}

        stats = {}
        for mode, usage in self.usage[client_ip].items():
            stats[mode] = {
                'daily': {
                    'used': usage['daily']['count'],
                    'limit': self.mode_limits.get(mode, {}).get('daily', 0),
                    'remaining': max(0, self.mode_limits.get(mode, {}).get('daily', 0) - usage['daily']['count']),
                    'resets_at': usage['daily']['reset_time'].isoformat()
                },
                'monthly': {
                    'used': usage['monthly']['count'],
                    'limit': self.mode_limits.get(mode, {}).get('monthly', 0),
                    'remaining': max(0, self.mode_limits.get(mode, {}).get('monthly', 0) - usage['monthly']['count']),
                    'resets_at': usage['monthly']['reset_time'].isoformat()
                }
            }

        return stats

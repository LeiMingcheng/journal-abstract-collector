import time
import threading
from functools import wraps
from typing import Callable


class RateLimiter:
    """Thread-safe rate limiter using time.sleep and threading.Lock."""

    def __init__(self, calls_per_second: float):
        """
        Initialize rate limiter.

        Args:
            calls_per_second: Maximum number of calls allowed per second
        """
        self.min_interval = 1.0 / calls_per_second
        self.last_call_time = 0.0
        self.lock = threading.Lock()

    def __call__(self, func: Callable) -> Callable:
        """Decorator to rate limit a function."""
        @wraps(func)
        def wrapper(*args, **kwargs):
            with self.lock:
                elapsed = time.time() - self.last_call_time
                if elapsed < self.min_interval:
                    sleep_time = self.min_interval - elapsed
                    time.sleep(sleep_time)

                self.last_call_time = time.time()

            result = func(*args, **kwargs)
            return result

        return wrapper


# Global rate limiters for different APIs
crossref_limiter = None
openalex_limiter = None
semanticscholar_limiter = None


def init_rate_limiters(crossref_rate: float = 1.0,
                       openalex_rate: float = 1.5,
                       semanticscholar_rate: float = 10.0):
    """Initialize global rate limiters."""
    global crossref_limiter, openalex_limiter, semanticscholar_limiter

    crossref_limiter = RateLimiter(crossref_rate)
    openalex_limiter = RateLimiter(openalex_rate)
    semanticscholar_limiter = RateLimiter(semanticscholar_rate)

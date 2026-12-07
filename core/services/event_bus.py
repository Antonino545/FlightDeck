"""
Thread-safe EventBus (Publish-Subscribe) for FlightDeck.
Allows loose coupling across background workers, UI controllers, and services.
"""
import threading
import logging
from collections import defaultdict
from typing import Callable, Dict, List, Any

logger = logging.getLogger("FlightDeck.EventBus")

class EventBus:
    """Thread-safe event dispatcher supporting synchronous and asynchronous subscribers."""
    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super(EventBus, cls).__new__(cls)
                cls._instance._subscribers = defaultdict(list)
                cls._instance._sub_lock = threading.RLock()
            return cls._instance

    def subscribe(self, event_name: str, handler: Callable[..., Any]) -> None:
        """Register a callback for an event name."""
        with self._sub_lock:
            if handler not in self._subscribers[event_name]:
                self._subscribers[event_name].append(handler)
                logger.debug("Subscribed %s to '%s' (%d handlers).", getattr(handler, "__qualname__", repr(handler)), event_name, len(self._subscribers[event_name]))

    def unsubscribe(self, event_name: str, handler: Callable[..., Any]) -> None:
        """Unregister a callback for an event name."""
        with self._sub_lock:
            if handler in self._subscribers[event_name]:
                self._subscribers[event_name].remove(handler)
                logger.debug("Unsubscribed %s from '%s'.", getattr(handler, "__qualname__", repr(handler)), event_name)

    def publish(self, event_name: str, **kwargs) -> bool:
        """Dispatch event and report whether any subscriber handled it."""
        with self._sub_lock:
            handlers = list(self._subscribers.get(event_name, []))

        logger.debug("Publishing '%s' to %d handlers with payload keys=%s.", event_name, len(handlers), sorted(kwargs))

        delivered = False
        for handler in handlers:
            try:
                handler(**kwargs)
                delivered = True
            except Exception as e:
                logger.error(f"Error in EventBus handler for '{event_name}': {e}", exc_info=True)

        return delivered

    def clear(self) -> None:
        """Clear all subscriptions (primarily used for unit tests)."""
        with self._sub_lock:
            self._subscribers.clear()
        logger.debug("Cleared all EventBus subscriptions.")

# Global shared instance
event_bus = EventBus()

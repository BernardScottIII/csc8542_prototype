"""Core component: turns injury events into emailed notifications.

Flow: data publishes to the Redis stream ``events:injury`` -> EventDispatcher
reads it, fetches one summary per event and enqueues one job per follower on
``notify:queue`` -> WorkerPool threads send each job over SMTP (Mailpit).
"""

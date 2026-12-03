On POSIX, pressing Ctrl+C gives a spawned benchmark a chance to handle
``KeyboardInterrupt`` and run its ``teardown()`` before ASV terminates the process group.

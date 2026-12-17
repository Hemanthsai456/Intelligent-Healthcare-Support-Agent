class RetryableJobError(Exception):
    """A transient failure: the queue retries the job (with backoff) unless it was the last attempt."""

    def __init__(self, code: str, detail: str = "Temporary failure; the job will be retried.") -> None:
        super().__init__(code)
        self.code, self.detail = code, detail

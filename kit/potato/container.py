"""The task environment as the tools see it: every failure of it is a RuntimeError or a TimeoutError."""


class Container:
    """Harbor's environment. In round 2 another implementation stands behind the same methods, and its
    errors may have other types. The tools handle these two, so all others become a RuntimeError."""

    def __init__(self, environment):
        self._environment = environment

    def __getattr__(self, name: str):
        return getattr(self._environment, name)

    async def exec(self, *args, **more):
        return await self._guard(self._environment.exec(*args, **more))

    async def upload_file(self, *args, **more):
        return await self._guard(self._environment.upload_file(*args, **more))

    @staticmethod
    async def _guard(work):
        try:
            return await work
        except (RuntimeError, TimeoutError):
            raise
        except Exception as exc:
            raise RuntimeError(f"The environment failed ({type(exc).__name__})") from exc

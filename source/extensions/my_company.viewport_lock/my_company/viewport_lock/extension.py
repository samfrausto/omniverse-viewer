import omni.ext
import omni.ui as ui
import omni.kit.app
import omni.usd
import carb.settings
import asyncio

VIEWPORT_TITLE = "Viewport"


class ViewportLockExtension(omni.ext.IExt):
    """Prevents the viewport window from being closed in a streaming-only app.

    On startup it disables the close button on the viewport window tab.
    A periodic watchdog re-checks every 2 seconds: if the window was closed
    (e.g. via keyboard shortcut), it forces a new viewport to open.

    Also auto-opens a USD stage if /app/auto_load_usd is set.
    """

    def on_startup(self, ext_id):
        self._running = True
        self._lock_viewport()
        self._watchdog_task = asyncio.ensure_future(self._watchdog_loop())
        self._try_auto_load_stage()

    def _try_auto_load_stage(self):
        settings = carb.settings.get_settings()
        stage_path = settings.get("/app/auto_load_usd")
        if stage_path:
            async def _open():
                await omni.kit.app.get_app().next_update_async()
                omni.usd.get_context().open_stage(stage_path)
            asyncio.ensure_future(_open())

    def on_shutdown(self):
        self._running = False
        if self._watchdog_task and not self._watchdog_task.done():
            self._watchdog_task.cancel()

    def _lock_viewport(self):
        for w in ui.Workspace.get_windows():
            if w and w.title == VIEWPORT_TITLE:
                w.flags = w.flags | ui.WINDOW_FLAGS_NO_CLOSE
                return True
        return False

    async def _watchdog_loop(self):
        while self._running:
            await asyncio.sleep(2.0)
            if not self._running:
                break
            found = self._lock_viewport()
            if not found:
                self._reopen_viewport()

    def _reopen_viewport(self):
        try:
            from omni.kit.viewport.window import ViewportWindow
            vp = ViewportWindow(VIEWPORT_TITLE)
            vp.flags = vp.flags | ui.WINDOW_FLAGS_NO_CLOSE
        except Exception:
            ui.Workspace.show_window(VIEWPORT_TITLE, True)
            self._lock_viewport()

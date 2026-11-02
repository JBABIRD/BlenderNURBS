# SPDX-License-Identifier: GPL-3.0-or-later
class NurbsM1:
    def create_fixture(self, execution_context: str, **options: str) -> set[str]: ...
    def refresh(self, execution_context: str) -> set[str]: ...

class WM:
    def tool_set_by_id(self, *, name: str) -> set[str]: ...
    def call_menu_pie(self, execution_context: str, *, name: str) -> set[str]: ...

nurbs_m1: NurbsM1
wm: WM

class NurbsM2:
    def dispatch(self, execution_context: str, undo: bool, *, action_id: str) -> set[str]: ...

nurbs_m2: NurbsM2

class NurbsM21:
    def activate(self, execution_context: str, *, action_id: str) -> set[str]: ...

nurbs_m21: NurbsM21

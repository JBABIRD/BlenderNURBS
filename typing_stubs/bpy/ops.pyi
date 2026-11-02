# SPDX-License-Identifier: GPL-3.0-or-later
class NurbsM1:
    def create_fixture(self, execution_context: str, **options: str) -> set[str]: ...
    def refresh(self, execution_context: str) -> set[str]: ...

class WM:
    def call_menu_pie(self, execution_context: str, *, name: str) -> set[str]: ...

nurbs_m1: NurbsM1
wm: WM

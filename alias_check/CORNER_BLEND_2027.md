<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Surfaces > Corner Blend, Alias 2027.1 (2026-12-08): first look, nothing built yet

Option window "Corner Blend Control" (defaults): Continuity Type G1 Tangent, Explicit Control off. 3 Surface Blend
Options: Base Curve Type Freeform, Base Blend Control Form Factor, Form Factor 1.0, Side A Param 0.5, Side B Param
0.5, Align Base Edge off, Planarize U Hull off. 4 Surface Blend Options: Edge Shape 1 .. 4 = 1.0. After the picks
also Blending Options: U Blend 0.5, V Blend 0.7, Middle Edge Shape 1.0. Buttons Update, Undo All, Next.

Prompts: "Select 3 or 4 intersecting blend surfaces, then click Accept." -> "Select base surface, then click
Accept." -> "Change parameters, then click Build." (no Build button appeared; Update stayed disabled).

Test: the Ball Corner part (three 10 mm fillets made with the surface_fillet recipe, Trim Automatic). Picked the
three fillets, Accept, base Fillet_srf#3 (Accept: nothing), then Fillet_srf#2 (Accept: the Build prompt). Nothing
was built. Probably the blends must cross each other (untrimmed, overlapping in the corner), or Build is elsewhere;
not tried further. Surfcore's Corner Blend still runs Corner Fill (three degree-7 patches).

Second try (2026-12-09): three untrimmed 10 mm fillets (Trim Off) overlapping in the box corner, picked (Shift+click
adds), Accept; base surface: Fillet_srf#2 (Accept: nothing), the floor (not taken), Fillet_srf (Accept: "Change
parameters, then click Build."). No Build button showed; Update stayed disabled; Next built nothing. The API docs
of the Alias MCP have no entry for Corner Blend. Still no result to compare.

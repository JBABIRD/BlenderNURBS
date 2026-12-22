# Deviation Table in Alias 2027.1 (compared 2026-12-22)

Windows > Information > Deviation Table, with a Curve to Curve locator (command MinMaxDeviation) from dt_a, CVs (0 / 30 / 60 / 90, 0, 0), to dt_b,
CVs (0, 20), (30, 20), (60, 10), (90, 10), mm. Its Save file: `deviation_table_2027.txt` (plain text, fixed columns).

- Columns X1 Y1 Z1 (the sample), X2 Y2 Z2 (the point it is measured to), Gap G0, Angle G1, Curvature G2; above the rows the objects' names.
- Bands, also after Reset Band: Min Gap G0 0.001, Max infinity; Min Angle G1 0.1, Max 90; Min Curvature G2 0.1, Max 1. Values in the band have a blue
  ground (here every gap). A column that was not measured is not coloured (Angle G1 shows -0.0175 there).
- The largest gap says MAX, the smallest min: 20.0000MAX, 10.0000min. Buttons Save, Clip To Band, Reset Band.
- The simple Deviation measure (two points) does not fill the table.
- 40 samples evenly along dt_a. Surfcore's Curve to Curve takes 51; Alias' rule for the number was not looked for.

Surfcore: the same bands, marks, MAX / min and columns (the points in a sidebar of 620 px or more), .csv in place of the text. Not compared: what Clip To Band
keeps when several columns are measured (Surfcore: a row with any value in its band), the red arrow, other kinds of locators.

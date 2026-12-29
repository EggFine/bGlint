# Controlled light experiment, locked before new captures

The historical 24 assets, previous camera batches, prior 2.5 failures and all
planning measurements are development material. The planning study removed
the whole roughness correction. It did not measure the half or increased
coefficients. Do not tune the test or the release policy on these results.

On the original 2.4 pair and the 12 poses in light-flat, measure
forest_ground_05 and mixed_brick_wall at 4× AF, both 64 and 256 taps.
Keep geometry, texture sample, decoded direction, peak, light, view and
reference fixed per pixel. Change only the final subtracted correction
in the diagnostic pass. Predict that halving this term lowers temporal
RMSE, and multiplying by 1.5 raises it, against the original coefficient.
Reconstruct gain 1 independently, requiring agreement to 1e-6 absolute.
Zero motion must have zero temporal energy. Compare both orders of the
same light path. Record highlight cost. Require the predicted directions
on both named inputs at both densities and verify the whole-image residual
identity independently before testing a baking candidate. This is a test of
the contribution of the term. It cannot identify an individual multiplicand.

Also cover coral_ground_02, all nine original radial choices, three passing
controls (white_sandstone_bricks, rock_tile_floor, wooden_gate), plus the
nine 2.5 failure paths. On the flat light sweep vary one factor at a time
from 4× AF, 64 taps, plane to 1× AF, 256 taps or sphere. For the first three
add camera motion, reverse, static and 23/45 poses. Fix the geometric
transform and repeat count across matched settings where applicable.
The nine 2.5 paths retain their own original poses and AF. Report physical
hardware separately. No native filter weights are inferred.

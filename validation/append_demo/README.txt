MOSAIC PREP   /   STITCHED SLIDE + RAW TILES
Synthetic append demo 1.0     |     Tested with Mosaic Prep 0.9.0 on CPU

GET STARTED
Open Mosaic_Prep_Quickstart.html for an interactive preview of the registered
output. All images and measurements are simulated. No model download, patient
images or original cycle 1 tiles are needed. Keep the inputs in place.

1. Extract the entire ZIP. Open Batch in Mosaic Prep. Choose an empty output
   directory outside AppendDemo. Select JSON manifest and open batch.json.
2. Click Start batch. Prep imports the reference, appends cycles 2 and 3
   and creates an offline Mosaic story and a 12-channel OME-TIFF.
3. Open the completed project. In Registration QC compare DNA_1 and DNA_3.
   Click Scan pair and turn on Tissue. Check the square near the center of
   the slide. Open Cycle report to inspect the per-cell results.

MANUAL TEST
Open stitched / Orion > select reference/slide.ome.tiff > Inspect.
Confirm DNA_1 as the reference, 0.5 micrometers per pixel and four channels.
Import reference/nuclei.tif as Nuclei and reference/cells.csv as the original
measurements. Select Create project.

Choose Append cycles. Select the tiles folder to add both rounds at once,
or select tiles/cycle02 first and add tiles/cycle03 to the resulting project.
Select the first channel of each incoming cycle, 25% grid overlap and None
for tile correction. Keep Adaptive cycling and Reuse on. Select Create
extended project. Let Prep estimate the shifts.

To try fresh segmentation, omit BOTH the mask and cell table during import.
That is a separate experiment. The checker expects the original labels.

INPUTS
reference/slide.ome.tiff    One assembled 1,536 x 1,248 px OME-TIFF.
reference/nuclei.tif        uint32 nuclear labels 1-2780 with 0 as background.
reference/cells.csv         Four original marker means, centroids and area.
tiles/cycle02/              20 unstitched four-channel fields, intact tissue.
tiles/cycle03/              20 unstitched four-channel fields, signal loss.
tiles/markers.csv           Ordered markers for the two incoming cycles.
batch.json                  Relative paths for the automatic CPU run.

All fluorescence images are 16-bit CYX. Each incoming acquisition has four
rows and five columns of 384 x 384 px tiles with 96 px overlap on both axes.
r00_c00 is the upper-left field. The first cycle was assembled by averaging
exact overlaps. No source tiles for that cycle are included.
  1    DNA_1  PanCK  CD45  CD31
  2    DNA_2  CD3    CD8   Ki67
  3    DNA_3  CD20   CD68  SMA

GROUND TRUTH
truth/design.json           Seed, offsets, geometry and loss parameters.
truth/positions.csv         Expected tile origins in reference pixels.
truth/means.csv             Independent native means for all 12 channels,
                            signal-loss fractions and pattern labels.
SHA256SUMS.txt              Input, truth and manifest checksums.

X increases rightward and Y downward from the upper left. Nominal stage
positions have 288 px spacing. The actual top-left coordinates are
  cycle 2    X = 288*col + 12   Y = 288*row - 8
  cycle 3    X = 288*col - 9    Y = 288*row + 11
Negative origins are intentional. All nuclei are within both acquisitions.

In cycle 3 every channel is blank for 784 <= X < 1008 and 500 <= Y < 724.
loss_fraction gives the fraction of a label's pixels inside this region.
loss_core identifies nuclei entirely within the rectangle inset by 18 px.
Native means were calculated on the original simulated fields before tile
extraction. Small deviations are expected after subpixel registration.
The pattern labels and markers are illustrative. The blank area models
complete signal loss and does not establish biological sensitivity.

CHECK THE RESULT
The batch output contains these paths under Demo/
  append-002/project/                    Final virtual project and analysis.
  append-002/project/adaptive/           Cycle report, review CSV and QC maps.
  story/story.html                      Portable Mosaic story.
  ome/slide.ome.tif                     Combined native 12-channel OME-TIFF.
The final project's analysis.json identifies the active cell table folder.
Only cells_review.csv has the expected 336 blank entries for the 84 candidate
nuclei across four cycle 3 markers. The measured cells.csv is unchanged by QC.

Run this command from the extracted AppendDemo directory with Python 3.10+
and the path to your batch output folder or the final project directory.

  python check_run.py "PATH_TO_RESULTS"

The checker uses only the Python standard library. On Windows you may replace
python with the quoted path to Mosaic Prep's runtime\\python.exe. See
validated.txt for the observed results. The tolerances apply to this demo only.

TEST PAUSE AND RESUME
Use Pause after stage, wait for Paused and later resume from the same output
folder. To stop precisely after cycle 2, run these commands from AppendDemo
in the Mosaic Prep source environment. Replace PREP with the directory
containing batch.py. Use an unused sibling folder for Results. The last
batch command verifies all five stages and skips the completed work.

  python "PREP/batch.py" batch.json ../Results --pause-after 2
  python "PREP/batch.py" - ../Results
  python "PREP/batch.py" - ../Results
  python check_run.py ../Results

REGENERATE THE NUMERIC EXAMPLE
Run "python generate.py ../NewDemo" to recreate the numeric inputs, truth
and manifest. The optional --seed creates a different phantom. The preview,
measured results and expected counts refer to seed 20261231. The generator
does not recreate the preview or measured report. Tested with Python 3.12,
numpy 1.26.4, scipy 1.12.0, tifffile 2024.9.20 and imagecodecs 2024.9.22.
File checksums may vary across platforms or library versions.

Tutorial    https://jrlin1001.github.io/mosaic-prep/#append-demo
Release     https://github.com/jrlin1001/mosaic-prep/releases/tag/v0.9.0

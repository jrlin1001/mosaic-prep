# Batch Manager validation

The fixtures exercise the actual local processing engine. Run commands from the repository root with Prep's dependencies installed. Choose fresh output folders.

## MCMICRO Exemplar-002

~~~sh
python get_example.py examples/exemplar-002
python validation/v19/exemplar_batch.py examples/exemplar-002 results/exemplar --report results/exemplar.json
~~~

The [CPU run](exemplar-results.json) verified all 31 input digests, discovered one raw sample, used the supplied illumination profiles and assembled 10 cycles, 30 reference fields and 40 channels. Watershed with a 17 px diameter retained 25,874 objects after filtering small fragments. The table contained all 40 markers. The story contained all 40 display channels. Restart reused five stages and preserved the measurement CSV checksum.

The assembly reported two tile groups. Sampling four 256 px windows per channel flagged uneven signal in SMA and CD14 and low focus in KERATIN. Inspect these regions before interpretation. This is a processing regression on a single slide. Neither the count nor the flags establish biological ground truth.

## Synthetic Orion and H&E

~~~sh
python validation/v19/orion_cohort.py generate examples/Orion
python batch.py examples/Orion/batch.json results/orion --max-parallel 2 --memory-gb 2
python validation/v19/orion_cohort.py check examples/Orion results/orion --report results/orion.json
python batch.py - results/orion
~~~

The [four-slide results](orion-results.json) cover eight IF channels per specimen and four independently simulated H&E views. The control uses the imposed transforms and raw IF pixels. Sequential and two-worker runs agreed. Restart reused 24 stages. These are simulated transformations. Validation with repeated physical acquisitions remains necessary.

## Browser exercise

Install Playwright and Chromium in the test environment. The test accepts an optional separate Prep interpreter via --python or the packaged launcher via --standalone.

~~~sh
python -m pip install playwright
python -m playwright install chromium --only-shell
python validation/v19/check_manager.py examples/Orion results/ui --exemplar results/exemplar
python validation/v19/orion_cohort.py check examples/Orion results/ui/queue
~~~

The [browser run](browser-results.json) exported CSV and Excel sheets, reimported Excel, saved and reapplied a processing template, tested one slide, paused the full queue, reloaded the page, resumed, filtered the eight thumbnails and downloaded both QC reports. The number of stages reused depends on when the pause is requested. The check also opens a finished project and the saved Exemplar-002 queue. Omit --exemplar for an Orion-only test.

~~~sh
python -m unittest -v test_batch test_batch_manager test_batch_inputs test_scheduler test_batch_histology test_batch_report
~~~

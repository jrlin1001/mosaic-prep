.passed == true and .synthetic == true and .platform == $platform and .version == $version
and .executable == (if $platform == "Windows" then "Start Mosaic Prep.exe" else "app.py" end)
and ([.batch24, .quick50] | all(
  .folder_csv_excel_match and .stories == .slides and .stages == .reused
  and (.peak_parallel | numbers) >= 1 and .peak_parallel <= 2
))
and (.batch24 |
  .slides == 24 and .stages == 144 and .thumbnails == 48 and .objects == 9992
  and .means_checked == 79936 and (.max_abs_mean_error | numbers) <= 1e-8
  and .labels_preserved and .qc_targets == 6 and .fits_awaiting_review == 24
  and (.cycle_max_error_px | numbers) < 0.1 and .he_probe_count == 840
  and (.he_mean_error_px | numbers) < 1 and (.he_max_error_px | numbers) < 1.5
)
and (.quick50 |
  .slides == 50 and .stages == 150 and .thumbnails == 50 and .planes_checked == 100
  and .clipping == ["Case-010", "Case-020", "Case-030", "Case-040", "Case-050"]
)

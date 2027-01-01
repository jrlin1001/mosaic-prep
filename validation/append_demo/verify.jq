# Shared checks for the CPU test report and the Windows release artifact.
.schema == 1 and .passed == true and .fixture == "AppendDemo-1.0" and
.version == $version and .platform == $platform and
.cells == 2780 and .measured_means == 33360 and .retained_means == 11120 and
.direct_matches == 40 and (.max_error_px_by_cycle | length == 2 and all(.[]; type == "number" and . >= 0 and . < 0.25)) and
.qc_counts["2"].candidate == 0 and .qc_counts["3"].candidate == .fully_blank_hits and
(.fully_blank_hits | type == "number" and . >= 78 and . <= 103) and
(.fully_blank_hits + .fully_blank_missed == 103) and .false_hits == 0 and
.blanked_values == 4 * .fully_blank_hits and
.resumed_stages == 2 and .skipped_on_repeat == 5 and
(.verified_files | type == "number" and . > 0) and
(.ome_bytes | type == "number" and . > 0) and (.story_bytes | type == "number" and . > 0)

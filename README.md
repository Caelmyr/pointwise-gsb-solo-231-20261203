# MirrorDesk

MirrorDesk prepares a flat print for a single stationary view of an upright convex cylindrical mirror. Mark the real print table, enter the mirror and the camera geometry, and see where each artwork ray reaches the paper. Print the resulting PDF at 100%. A separate photographed reflection can be checked against the print or compared with another photograph on the same physical paper coordinates.

The included Ring Postcard artwork, print, base gauge and mirror photographs are **program-generated teaching originals**. They are available immediately and carry the original image and, where present, a separate support mask.

## Start

Run `./start.sh`, then open `http://127.0.0.1:20634/`. Docker binds the service to loopback and persists sources, layouts and reviews in the `mirrordesk-234_studio-records` volume. Use `MIRRORDESK_HOST_PORT` to select a different local port, or `./start.sh stop` to stop without removing that volume.

For a standalone local instance, use Python 3.11 and the versions in `requirements.lock`. Set `MIRRORDESK_DATA` to a writable local directory, `MIRRORDESK_BIND=127.0.0.1` and `MIRRORDESK_PORT=20634`, then run `python -m mirrordesk.web`. A prefilled `.wheelhouse` permits an offline Docker build. `.wheelhouse/.keep` is retained in the source ZIP so the directory is present after extraction.

## From artwork to a physical proof

Open **Open teaching studio**. The left rail shows the artwork, top-down paper ruler, mirror base gauge, nominal mirror photograph and an independently generated shifted return. The operation picker switches between these supporting originals in the demo. In your own studio, choose the relevant original explicitly.

| Operation | What it reads or produces |
|---|---|
| Register the printed ruler | Fits the actual photographed marks to a millimetre plane, then checks a mark withheld from the fit. |
| Measure mirror base footprint | Fits a circular base to valid photographed edge marks and reports radial error and angular extent. |
| Trace mirror rays from artwork | Reads the original artwork sites, mirror reflection point, outward normal and resulting physical paper coordinate. |
| Check printable artwork coverage | Counts distinct physical reasons for rays that cannot reach usable paper. Artwork support is reported separately. |
| Make the metric print sheet | Produces the continuous flat inverse-reflection artwork, its measurable print dimensions and available register marks. Download PNG or actual-size PDF. |
| Preview the reflected artwork | Renders how the planned real sheet will look from an entered station, with transparency where it contributes no supported ink. |
| Read paper sites back to the artwork | Maps a physical paper point to its exact contributing source pixel or reports blank paper. |
| Locate a measured reflection on paper | Reads the raw RGB of a selected original mirror pixel and shows its calculated physical paper site. |
| Check an independent mirror photograph | Compares predicted print colours with the independent acquisition, while tracking expected, missed and disagreeing source pixels separately. Rejected or inconclusive evidence cannot be verified. |
| Compare camera evidence on the paper | Matches each capture independently to physical paper sites, then reports shared or one-sided native support and signed colour differences. Each paired sampling record keeps both camera coordinates. |

Use **Save finding** to retain the capture identities, operation and settings. Saved findings can be reproduced, reviewed and downloaded even after restarting. **Exchange** verifies originals and masks in a portable ZIP and can restore its retained findings in a separate studio. The metric PDF is reproduced from the retained artwork and layout.

## Enter your own setup

- **Import original artwork or photograph** takes a single 8-bit PNG, JPEG, WebP or TIFF up to 18 MiB, 1,024 pixels on either side and 750,000 pixels. Partial alpha removes support. A same-size monochrome mask can mark additional gaps. Original uploads and masks remain independently downloadable.
- **Mirror, camera and paper setup** specifies the main dimensions. To enter altered camera pose or move the paper, use the advanced options. Steps that use photographed marks accept their original coordinates and real visible inks. The teaching studio includes one set of known dimensions. For another installation, enter the measured dimensions and placements.
- `mirror` holds `radius_mm`, `height_mm`, `center_x_mm` and `center_y_mm`. `sheet` holds `left_mm`, `top_mm`, `width_mm`, `height_mm`, optional `dx_mm`, `dy_mm` and `rotation_deg`. Table axes are fixed world millimetres and positive paper rotation is measured from the horizontal axis toward the increasing paper-row direction.
- `design_camera` and `observation_camera` use `eye_mm`, `aim_mm`, `focal_mm`, `image_width_mm`, and `image_height_mm`. The image plane is positioned in front of the camera along its viewing direction. Set `live_sheet` to the measured change in the real paper position. Without a new declaration, the expected paper pose remains the saved nominal pose. `reference_camera` and `reference_sheet` can supply the first pose explicitly for paired inspection.
- `paper_marks` takes at least three fitting marks and a held-out mark. Each has `id`, `native_xy`, `table_xy_mm` and expected `rgb`. Set `check:true` for an independent mark. `rim_points` takes visible original edge coordinates together with `rim_rgb`, `table_origin_px` and `gauge_pitch_mm`. `paper_points_mm` supplies print sites for provenance.

The model covers a circular vertical outer mirror, a flat paper table and single bounces. It uses nearest supported originals and a finite print raster. Output is capped at 1.9 million pixels and 1,900 pixels per edge. The calculated print appearance does not measure the actual printer, room lighting, or camera lens errors. Inspect a real mounted proof and enter the real setup before drawing conclusions. All downloaded print geometry is metric. Physical print accuracy still depends on the printer and paper.

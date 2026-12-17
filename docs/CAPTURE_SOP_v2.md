## Capture SOP

One person, one phone on a handheld gimbal, one continuous take. Written so that someone who has never seen the project can follow it and get the same kind of capture. The values below are the ones used for the submitted capture.

### Before filming (about 20 minutes)
- **Space:** complete rooms joined by doorways, on one floor. Open every door you will walk through, fully, before you start, and leave it that way. (In the submitted capture the room doors were still closed in the first hall shots; the pipeline masks them there and cleans the walked path, but the doorways stay the softest part of the model, so open them first.)
- **Lighting:** room lights on. Close curtains over large windows so no bright sun patch falls on walls or floor. The light must not change during the walk.
- **Clear the scene:** nothing that moves or flickers (fans off, screens covered or switched off), nobody else walking through, no furniture moved once filming starts.
- **Texture for blank walls:** a camera cannot track a plain wall. Tape newspaper sheets in a continuous band across every large blank wall, at about chest to head height. Printed text and photographs give thousands of distinct points. Remove them afterwards.
- **Scale:** two strips of coloured tape on the floor, exactly 1.000 m apart, in open floor.

### Device and camera settings
- A recent iPhone on a DJI handheld gimbal, filming through the DJI Mimo app, main (1x) camera. No LiDAR, depth sensor or other hardware.
- 4K (3840 x 2160) at 30 fps. HDR (HLG) video may stay on: the pipeline converts it to standard colour.
- Turn location off for the camera app. If a file already carries a position, blank it on the copy you share with `python scripts/redact_location.py <file>`; picture and sound stay byte for byte the same.
- Charged, 5 GB free, Do Not Disturb on, lens clean.

### Path and movement (one continuous recording)
1. Start in the first room, facing a door, and let the picture settle for a few seconds.
2. **Pace:** walk slowly and evenly. Turn with your whole body; never spin on the spot or whip the phone. The gimbal removes shake, not blur from fast turns.
3. **Height and aim:** phone around chest height, level or tilted slightly down, so walls and the base of furniture stay in view.
4. **In every room:** follow the walls, facing them, until you are back where you started; then take a second pass through the middle looking at furniture from two sides. Point at each corner, at the floor under tables and shelves, and once up at the ceiling.
   Film the floor while walking, with some furniture or tape in view: close-ups of plain tiles alone cannot be placed in 3D.
5. **Doorways:** walk through slowly while looking into the next room, so both rooms appear together for a few seconds. This is what joins the rooms in 3D.
6. **Finish** back in the first room, film the walls again briefly so the path closes a loop, and end on the two floor tapes from above.
7. Typical length: about 6 minutes for two connected rooms. Do not stop the recording in between.

### Quality gate (automatic, run straight after filming)
`python pipeline/run_all.py data/raw_capture data/venue --focal-px 1160` picks sharp frames, solves the camera positions, removes any wrongly placed camera, and reports how many frames were used and how much of the walkable floor was observed. Targets: at least 85 percent of frames used and at least 70 percent of the walkable floor observed. If a room falls short, film again with a slower pass through the weak part.

### Consistency check
Every step has a number (distance, resolution, height) or a visible result (newspaper band, both rooms visible in the doorway, closed loop), so different people can follow it the same way. The quality gate tells a new user at once whether a capture is good enough. The raw video and example frames from this capture are included in the submission.

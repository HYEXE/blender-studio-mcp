# Engine checks

The scored deliverables are the original files returned by each session. Keep diagnostics, repaired exports and engine conversions in separate folders.

## Three.js

Use a local copy of the Three.js ES modules and matching GLTFLoader and BufferGeometryUtils dependencies. The test page was exercised with Three.js revision 185. No engine code is bundled.

1. Copy `benchmarks/workshop/three.html` to an isolated web root as `index.html`. Put `three.module.js`, `three.core.js`, `loaders/GLTFLoader.js` and `utils/BufferGeometryUtils.js` at that root with the upstream directory structure.
2. For each arm, copy its original `workshop.glb` to `<arm>-<round>.glb` and serialize the list of `per_frame[].wrench` coordinates from its quality.json to the corresponding .json filename. Do not use model-generated reference values.
3. Serve only that directory on localhost. Open `/?cases=Lab-1,Studio9-1,Studio10-1` in a WebGL-capable browser. Repeat for rounds 2 and 3.
4. Inspect the JSON below the rendered models. It measures all 96 frames at 24fps with the original GLB's first clip and, separately, simultaneous playback of all clips. For a single clip both fields are the same. Check the maximum distance between Blender's reference and the imported wrench origin after converting Z-up to Y-up. Three frames per playback are rendered. The web viewer supplies its own lighting and camera.

## Unity

The optional Unity check uses **derived FBX files** to avoid assuming a GLB importer. This check does not demonstrate Unity GLB compatibility. In a clean test project with Unity 6000.6, copy `benchmarks/workshop/VerifyWorkshop.cs` under Assets/Editor. Export a separate FBX per submission with the following command.

```sh
"$BLENDER_PATH" --background --factory-startup --disable-autoexec --python-exit-code 1 --python benchmarks/workshop/unity_fbx.py -- "$TEST_PROJECT" benchmark-runs/astra/Lab-1
```

For each FBX provide a sibling .txt with 96 lines of expected distances from the original frame 1 wrench location, using the Euclidean norm in Blender units. Start the test project in batch mode with the Unity CLI, forwarding `-nographics -executeMethod VerifyWorkshop.Check`. Inspect the exit status and verified.csv. The test samples the imported animation clip and validates displacement magnitude, renderer presence and clip duration. It does not validate sign, materials, play mode or frame rate during gameplay. Never treat an editor startup timeout or a missing report as a pass.

## Multi-domain probes

Use suite/three.html with the same ES module dependencies and local HTTP setup as above. File stems now include domain, arm and attempt, e.g. architecture-RC2-1. The matching JSON contains keys (object names) and points (frame × object × XYZ). Use Wrench, both door centers, both ends of the light bar or Boat, as appropriate. Configure the cases URL parameter with comma-separated stems. The viewer disables any imported lights, applies common lights and an ACES tone map, and supplies its own camera. This is a motion and loading check. Judge image quality from the original Blender render.

The FBX checker accepts a 48- or 96-line reference file for each derived FBX. Use the displacement from the first frame for Wrench, Door_L, BarTip or Boat. VerifyWorkshop.cs samples the clip using the number of reference lines. The comparison covers one displacement magnitude per frame. A successful FBX test does not imply GLB support in Unity.

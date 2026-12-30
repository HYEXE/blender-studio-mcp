# Execution and data boundaries

The frontend and backend exchange local stdio messages. Blender Lab MCP talks to its add-on over a local socket. Use a trusted workstation, a loopback-only bridge and a separate test scene. This project does not add authentication to the bridge. Never expose it on a shared interface.

- Keep `STUDIO_TRUSTED=0` for routine discovery. This limits calls through Studio only. Paths, object names, file summaries and screenshot pixels can still be sensitive. Your MCP client decides what is sent to a model.
- `STUDIO_TRUSTED=1` grants arbitrary local Python execution. Review scripts and input files. The SDK, marker checks, object validation and command-line mode do not isolate an untrusted program.
- Timeouts do not cancel all work inside Blender. Verify the scene before retrying. A position checkpoint is session-bound and a clip backup is action-specific. Back up important files independently.
- Benchmark code belongs on a disposable scene. Model generation is separate from execution. Never automatically execute an unreviewed completion.
- Keep test assets, local configurations, logs, tokens and machine-specific paths out of public build artifacts.

If you discover an issue, report it privately to the maintainer of the checkout. Include the package and Blender versions and a minimal synthetic reproduction. Do not post private scenes, configs or credentials in public issues.

In 0.6, STUDIO_PROFILE=guided limits execute to a typed step list. This is not an OS sandbox. STUDIO_TRANSPORT=direct uses the same loopback add-on protocol for trusted live code. STUDIO_TRANSPORT=backend retains the older path. Neither transport replays failed writes automatically.

The opt-in production profile accepts SDK Python with the same local privileges as Full. STUDIO_TASK changes hints only. Use a trusted, private directory for checkpoints and resume records. Local digests detect accidental changes. They do not authenticate untrusted scripts, files or manifests. Do not load checkpoints from untrusted sources. A failed stage may leave scene changes and external files. Inspect them and reopen a known-good snapshot in a separate instance before resuming.

Verified delivery uses a fresh local Blender process with automatic script execution disabled. It reads back the newly exported GLB in temporary storage. The helper checks positional consistency only. A successful readback does not make arbitrary downloaded scripts or files trustworthy. Use a private output directory, avoid running simultaneous edits against the same scene, and inspect any partial artifacts after a crash.


Snapshots can contain the full project, including packed assets. Keep STUDIO_RECOVERY_DIR private, outside version control, synced folders and shared web roots. Retention applies only inside one server session. SHA-256 checks detect accidental corruption and are not an authenticity guarantee. Never load an untrusted recovery archive. Do not blindly retry a disconnected write. A post-edit snapshot failure does not undo a successful edit.

## Opt-in background delivery

Use a private local STUDIO_JOB_DIR for trusted production asset work. It contains complete snapshots, requests, receipts and logs. Anyone sharing that location can see the same jobs. Do not use a shared, synced or untrusted directory. A detached supervisor can outlive its MCP connection. Check status by ID before resubmitting. Cancel queued or rendering jobs through the original spool. Publication is final. The one-hour worker deadline excludes queueing and the initial synchronous snapshot. Never remove active job directories. Inspect partial output after a machine failure. Only use trusted assets, including linked libraries and compositor configurations. The worker disables script auto-execution, but a Blender process can still access local data.

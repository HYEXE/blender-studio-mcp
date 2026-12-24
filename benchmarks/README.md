# Paired benchmark protocol

Run only in a local test environment with the official Blender Lab bridge installed. The harness creates a factory fixture, serves it on a separate loopback port and verifies its identity. Both servers receive the same saved fixture before every task. Set `BLENDER_PATH` to the absolute Blender executable and `STUDIO_BACKEND` to the separate `blender-mcp` executable. Run from the source root after `uv sync --locked`.

## Fixed workflows

```sh
export PYTHONPATH=src
uv run --locked python benchmarks/paired.py benchmark-runs/fixed 6
uv run --locked --with tiktoken==0.13.0 python benchmarks/analyze.py benchmark-runs/fixed
```

The core set runs without any game assets. To also measure rig inspection, retargeting, foot lock, hand contact, LOD and GLB export, set `STUDIO_CAT_GLB` and `STUDIO_RABBIT_GLB` to the two separate motion assets described in the phase 4 guide. These tests depend on their exact bone names and animations. Use fresh output directories. No character files are distributed.

- `cases.py` contains the actual programs, including a raw Python control. Programs are hand-written, single-call recipes. Both clients know their interfaces in advance. Studio calls may validate more conditions, create backups or verify results internally.
- `paired.py` reverses the order across tasks and rounds. It times only the external tool call, including the Studio backend hop, not setup, model inference or judging. Each session is warmed by one identity probe. Symbol lookup includes an intentional edge case known to return a partial result upstream.
- `judge.py` independently measures scene geometry, interpolation, evaluated joint positions and reimported output. A tool must return without error and pass every check. The first round renders two tasks in Cycles for pixel comparison. Timings include no judging renders.
- `analyze.py` counts compact UTF-8 JSON tool requests and the returned text blocks using o200k_base. For definitions it measures both the full tools/list array and the reduced name, description, inputSchema representation. The handshake instructions are counted separately. No image, model chat wrapper, repeated history, internal Python wrapper, transport envelope or duplicate structuredContent is added to exchange tokens. Counts are reproducible measures of text size, not bills.
- `samples.jsonl` may contain local paths or error messages. Do not publish raw session directories. The numeric report and summary CSV are separate.

## Model-driven trials

```sh
uv run --locked python benchmarks/model.py benchmark-runs/model
```

This sends four fixed prompts, each with three seeds and both tool inventories, to a local Ollama instance at 127.0.0.1. The qwen3.5:9b model must already be available. Generation uses the actual instructions and all input schemas, with a one-call budget and no automatic repairs. It does not run the generated code. Prompt and completion counts come from Ollama. A reply is not fed back to the model. This setup tests first-attempt tool use without additional reference lookups, not an unrestricted agent session.

Review **every** proposal, function name and argument in the chosen JSONL before replaying. Never execute untrusted code. The optional replay script requires the SHA256 of the reviewed file. A digest alone does not establish safety. Run it in an isolated environment with no sensitive data.

```sh
uv run --locked python benchmarks/replay.py benchmark-runs/reviewed benchmark-runs/model/generations.jsonl --reviewed-sha256 REVIEWED_DIGEST
```

The script replays the original arguments on the disposable fixture. Missing or invalid single live calls count as failures. No automatic prompt edits, code correction or retry is applied. Match the replay records to model output by side, task and seed. Preserve failed trials and the original protocol when comparing versions.

## 0.6 comparison

Install the previous candidate (0.5.0rc1) in a separate environment and point STUDIO_PREVIOUS to its console executable. Version identity is checked at startup. The original server command is still STUDIO_BACKEND. The SDK host needs both local servers and the same Blender executable. For asset requirements see the fixed workflow instructions above.

    uv run --locked python benchmarks/compare.py benchmark-runs/six/fixed
    uv run --locked python benchmarks/profile_execution.py benchmark-runs/six/profile
    uv run --locked python benchmarks/three.py benchmark-runs/six/llm Blender Previous Studio Guided

The fixed comparison uses six permutations, a newly reloaded scene for each task, and the same two Studio recipes. Each side sees every ordinal position twice. "Studio" means full mode with the default direct transport. "Guided" is an additional profile of the same version and is only used for supported edits. The transport microbenchmark measures copies of the same beveled object, also through the optional upstream route.

Generation uses Ollama locally. Initial prompt text, tasks, temperature, token budget and seeds are shared. Keep raw transcripts in the local work area. Never send unreviewed output to a bridge. Review each side separately including all code and fields. Bind each review to the exact bytes with SHA256, then run, for example:

    uv run --locked python benchmarks/compare.py benchmark-runs/six/first-Studio --review benchmark-runs/six/llm/Studio.jsonl --reviewed-sha256 REVIEWED_DIGEST
    uv run --locked python benchmarks/retry.py benchmark-runs/six Studio 41
    uv run --locked python benchmarks/compare.py benchmark-runs/six/second-Studio --review benchmark-runs/six/retry/Studio.jsonl --reviewed-sha256 SECOND_REVIEWED_DIGEST --final

Repeat for other sides. Skip the second replay if no repair calls were generated. The first replay checks resulting objects and obtains relevant references on failure. The controller supplies diagnostics, actual scene state and retrieved reference text to one follow-up generation. Each repair starts with a clean copy of the same fixture. Only the previous write/detail tools are offered on retry. The controller chooses reference topics, and the model chooses its call and arguments. The seed argument selects the subset to retry. Omitting the seed list retries failures across all initial seeds. Only compare equal retry budgets.

    uv run --locked --with tiktoken==0.13.0 python benchmarks/results.py benchmark-runs/six benchmark-runs/summary

The JSON and CSV separate generation and execution. Prompt and generated counts are actual Ollama values, including the re-presented history for the retry. Queue wait and prefix caching can affect request time. Compare fixed task latencies when inference is idle. The results of these four prompts are not a general measure of agent autonomy.

## 0.7 comparison with Codex-authored calls

Set STUDIO_PREVIOUS to the absolute console executable of a separate 0.6.0rc1 installation. The project source must be 0.7.0rc1. Run these commands from the project root with BLENDER_PATH configured.

    PYTHONPATH=src uv run --locked python benchmarks/seven.py benchmark-runs/seven
    PYTHONPATH=src uv run --locked --with tiktoken==0.13.0 python benchmarks/seven_results.py benchmark-runs/seven benchmark-runs/seven-report

The six prompts and calls in holdout.py were written in one Codex session with access to the implementation. The scripts use no inference service. They replay the same choices five times, rotating the order to cover all positions. Each run starts on a reloaded factory fixture. Lab uses bpy. Both Full profiles use the same two step batches and four SDK programs. Both Guided profiles get identical batches, including four operations absent from 0.6. The latter measures command coverage. These results do not measure blind agent success, prompt generation latency or model billing.

The judge in inspect_seven.py checks the evaluated scene, including 21 animation samples and IK target distance. Initial placement is specified by the calls. The judge scores final position. The first round renders three tasks in Cycles. Compare decoded RGBA. Timings exclude setup, judging, previews and the separate document probe. Each session estimate counts reduced tool definitions and instructions once, plus one request and one text response per task. Skip the aggregate duration and session comparison for an incomplete configuration. Raw reports include tool calls. Inspect them before sharing.

## Phase 8 robot production

Use a fresh output folder. Set BLENDER_PATH and STUDIO_BACKEND as above. STUDIO_PREVIOUS points to the executable in an isolated **0.7.0rc1** installation. No generation service is used.

    export PYTHONPATH=src
    uv run --locked python benchmarks/eight.py benchmark-runs/pip --rounds 6
    "$BLENDER_PATH" --background --factory-startup --disable-autoexec --python-exit-code 1 --python benchmarks/robot/judge.py -- benchmark-runs/pip/*-[0-5]
    "$BLENDER_PATH" --background --factory-startup --disable-autoexec --python-exit-code 1 --python benchmarks/robot/renders.py -- benchmark-runs/pip
    uv run --locked --with tiktoken==0.13.0 python benchmarks/eight_results.py benchmark-runs/pip benchmark-runs/pip-report
    "$BLENDER_PATH" --background --factory-startup --disable-autoexec --python-exit-code 1 --python tests/integration_assembly.py

Each plan uses the same Codex-authored blueprint and pose generator, with bpy on Lab, Full SDK and bpy on 0.7, and the production profile on 0.8. The runner reloads its disposable fixture, removes only its factory cube and rotates execution order across six permutations. The same external coordinator runs all three plans. Each includes four creation calls and four new blend saves. The 0.8 implementation also exercises resume separately. Count actual per-run tool arguments and returned text including paths, plus reduced definitions and instructions once. Setup, recovery, independent judging, rendering and video are excluded. A pipeline median measures local execution, including checkpoint recording. Paths can affect tokens. No billing data or AI generation time is inferred.

The judge evaluates every source frame, then reimports six files and compares every joint head at every frame. For the first run only, surface intersections are tested between each hand and head/chest plus between feet. The loop comparison offsets the intended root translation. The three first-run images compare Idle 1, Walk 10, Wave 33. Consult the raw results before interpreting failed or incomplete trials. These are repeated calls from one session with knowledge of the implementation.

For the separate 163-frame demo, use the command below. Omit --video for the blend and frame checks alone. This demonstration uses PIP-specific stance timing and two equal-length leg links to correct floor penetration during transitions. It is outside the timed workload.

    "$BLENDER_PATH" --background --factory-startup --disable-autoexec benchmark-runs/pip/Studio8-0/stages/export.blend --python-exit-code 1 --python benchmarks/robot/showcase.py -- benchmark-runs/pip-show --video

## Phase 9 independent Codex sessions

Use an authenticated Codex CLI, the official MCP executable, a fresh folder for each arm, and STUDIO_PREVIOUS pointing to an isolated 0.8.0rc1 executable. Each run consumes actual Codex usage. Review the prompt and run only on a trusted, disposable host. The CLI's approval reviewer evaluates MCP edits. The Blender bridge executes Python as the local user. No credential copying, local inference server or persistent client registration is needed.

    export PYTHONPATH=src
    uv run --locked python benchmarks/independent.py benchmark-runs/Lab Lab --model gpt-6-sol
    uv run --locked python benchmarks/independent.py benchmark-runs/Studio8 Studio8 --model gpt-6-sol
    uv run --locked python benchmarks/independent.py benchmark-runs/Studio9 Studio9 --model gpt-6-sol
    "$BLENDER_PATH" --background --factory-startup --disable-autoexec --python-exit-code 1 --python benchmarks/workshop/judge.py -- benchmark-runs/Lab benchmark-runs/Studio8 benchmark-runs/Studio9
    uv run --locked python benchmarks/independent_results.py benchmark-runs/report benchmark-runs/Lab benchmark-runs/Studio8 benchmark-runs/Studio9
    "$BLENDER_PATH" --background --factory-startup --disable-autoexec --python-exit-code 1 --python benchmarks/workshop/movie.py -- benchmark-runs/Studio9

Each process starts a new ephemeral thread in a dedicated directory. The prompt is byte-identical. All use the same requested model and reasoning setting. The only intended MCP is blender. The evaluator rejects other recorded MCP clients or shell commands. The agent writes its own solution from the prompt and can correct it. No shared robot plan is loaded. Each initial scene is a fresh Blender factory template with a different identity. Never publish raw event logs or local paths.

Record turn.completed usage exactly once. Input includes cache hits. Reasoning is already included in output. The summary adds only input and output. No conversion to money or character-count estimate is implied. MCP duration is the union of observed call intervals including review and response delays. The session time includes model inference and background work, but excludes launching the disposable Blender and post-run evaluation. Verify checks independently of the model's final answer. One run per arm does not establish a population success rate.

The independent check requires the original GLB to play with matching wrench motion when freshly imported into Blender. A separate post-run diagnostic evaluates default import, NLA unmuting, direct assignment of each imported action and slot, and a newly baked scene clip. It writes a new post directory and leaves the measured files and score untouched.

    "$BLENDER_PATH" --background --factory-startup --disable-autoexec --python-exit-code 1 --python benchmarks/workshop/repair_export.py -- benchmark-runs/Lab benchmark-runs/Studio8 benchmark-runs/Studio9

## Phase 10 · repeated GPT-6.3 Astra comparison

The workload uses the unchanged [workshop request](workshop/prompt.md) and [10 checks](workshop/rubric.md). Each invocation consumes real Codex quota. Do not run this part in unattended CI. The Codex command uses a disposable thread with automatic approval review. Use a dedicated machine or trusted local workspace. Expected tools run with local Blender user permissions. Set BLENDER_PATH, STUDIO_BACKEND, STUDIO_PREVIOUS (the **0.9.0rc1** console executable) and STUDIO_CANDIDATE (the **1.0.0rc1** executable). Use absolute paths and separate installed packages. The Lab version check expects the separate blender-mcp executable in its Python environment.

```sh
export PYTHONPATH=src
for trial in 1 2 3; do
    for side in Lab Studio9 Studio10; do
        uv run --locked python benchmarks/astra.py benchmark-runs/astra "$side" "$trial"
    done
done
"$BLENDER_PATH" --background --factory-startup --disable-autoexec --python-exit-code 1 --python benchmarks/workshop/judge.py -- benchmark-runs/astra/*-[123]
uv run --locked python benchmarks/repeated_results.py benchmark-runs/astra benchmark-runs/report
```

The example runs sequentially. The local candidate comparison used concurrent arms with sequential rounds within each arm, so wall times can reflect resource contention. Each arm used its own Blender process and bridge port. The launcher checks the installed version, pins gpt-6.3-astra with high effort and saves actual CLI usage. Each output folder is new. The summary rejects missing runs, mismatched prompt hashes, repeated thread identifiers and inconsistent versions. The ten checks form one pass/fail decision per scene. The independent session is the unit of analysis. A failure must remain visible in the denominator. Average, median, sample standard deviation and range refer to attempts with completed CLI usage. Do not silently replace an interrupted or incomplete trial. Preserve its record and document limitations separately.

The JSON and CSV summaries omit code, messages, environment variables and absolute paths. Keep the raw event logs local. Use [engine checks](../docs/engines.md) to test playback independently. A re-exported single clip can be useful for diagnosis and delivery but cannot replace the scored original.

## Phase 11 · four-domain release comparison

The suite covers character animation, architecture, product design and an outdoor environment. Each task starts from a new Blender fixture and an independent ephemeral Codex process. The fixed character prompt is the phase 10 brief. Other prompts combine the relevant file under suite with common.md. See [the predeclared criteria](suite/rubric.md). The first round, second round and third round are all included. The endpoint model requested is gpt-6.3-astra at high effort. No agent-generated programs or conversation state are shared between runs.

Each launcher invocation consumes real quota. Review the prompts before starting. Set BLENDER_PATH, STUDIO_BACKEND, STUDIO_PREVIOUS (isolated 1.0.0rc1) and STUDIO_CANDIDATE (isolated 1.0.0rc2). The local benchmark used six workers, two per arm, with staggered start times. The commands below show a sequential reproduction that reduces resource contention. Use a new root. Running all commands starts **36 sessions**.

```sh
export PYTHONPATH=src
root=benchmark-runs/suite
for trial in 1 2 3; do
    for task in character architecture product environment; do
        for arm in Lab RC1 RC2; do
            uv run --locked python benchmarks/multidomain.py "$root" "$arm" "$task" "$trial"
        done
    done
done
"$BLENDER_PATH" --background --factory-startup --disable-autoexec --python-exit-code 1 --python benchmarks/workshop/judge.py -- "$root"/character-*
"$BLENDER_PATH" --background --factory-startup --disable-autoexec --python-exit-code 1 --python benchmarks/suite/judge.py -- "$root"/architecture-* "$root"/product-* "$root"/environment-*
uv run --locked python benchmarks/suite_results.py "$root" benchmark-runs/comparison
```

For the GLB and FBX probes see [engine notes](../docs/engines.md). Only RC2 has rolling recovery enabled. The session-private snapshot directory is separate from submissions. Both Studio versions use production, interaction for characters and asset for the other tasks. The prior version and Lab run with their normal capabilities. No execution budget is enforced by the harness. The non-character prompts suggest batching calls. Include time for approvals and any automatic saves. Use the complete session counters once, keeping failed attempts and cached inputs visible. Inspect incomplete runs and report missing telemetry separately. Never replace missing usage with an estimate. The top-level evaluation process and offline engine review are outside these counters.

The code verifies 36 unique CLI thread IDs, requested model, effort, installed version, prompt hashes, QA totals and equal domain coverage. It reports per-domain and combined mean, median, sample standard deviation and success-only means. Check results do not replace a visual review. Model accounts, raw sessions, snapshots and external assets must stay outside the published tree.

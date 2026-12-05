---
name: lecture-notes
description: Turn a lecture-capture session folder (transcript.txt + frames/*.png) into mind-map style Markdown study notes (notes.md) with ASCII diagrams and a recall sheet, and update sessions/index.md. Use after stop_capture from the lecture-capture MCP, or when the user runs /lecture-notes <session folder> or asks to "make notes" for a captured lecture.
---

# Lecture notes from a capture session

<!-- Traceability: tags in [brackets] refer to req.md section 4.6. -->

The notes are for **coming back later and remembering**. The reader opens them days or weeks after
the lecture, with no video. So every idea gets three things: a **picture** (ASCII diagram), a **plain
explanation**, and a **hook** to remember it by. The mind map at the top shows how the ideas connect. [FR-N10]

## 1. Find the session [FR-N1]
- Argument given (`/lecture-notes <folder>`): use that folder.
- Otherwise use the `folder` returned by `stop_capture` / `capture_status`.
- Check that the folder has a `DONE` file. If it does not, call `capture_status` and wait until the state is FINISHED. If the state is CRASHED or FAILED, tell the user, then continue with whatever was captured.

## 2. Read everything in time order [FR-N2] [FR-N3]
1. Read all of `transcript.txt`. Each line is `[HH:MM:SS] text`, where the time is seconds since capture start.
2. List `frames/*.png` with their sizes (`ls -l frames`). Names are `HH-MM-SS.png` on the **same clock**, so a frame and a transcript line with close times belong together.
3. Read the frames in name order (Read tool on each PNG).
   - At most ~40 frames: read them all.
   - More: read at least one frame every ~10 s, plus every frame whose file size differs by more than ~15% from the last one you read (a new slide or a new drawing). Frames that only differ by subtitles or the cursor can be skipped. Write short working notes after each batch of ~20.
   - Burned-in captions on a frame are often more accurate than the transcript. Use them to correct it.
   - Frames that show something other than the lecture (another app, the desktop) are not lecture content. Leave them out and mention them in the notes-meta comment.
4. Build a timeline that pairs each transcript line with the nearest frame at or before it.
5. Before writing, sketch the lecture's structure for yourself: the one main topic, its 2-5 branches, and the leaves under each branch. This becomes the mind map.

## 3. Write `notes.md` in the session folder [FR-N6] [FR-N10]
Use exactly these sections, in this order:

````markdown
# <Lecture title>
Captured: <date> · Duration: <HH:MM:SS> · Session: <folder name>

## Mind map
```text
                       <MAIN TOPIC>
                            |
        +-------------------+-------------------+
        |                   |                   |
    <Branch A>          <Branch B>          <Branch C>
    ~HH:MM:SS           ~HH:MM:SS           ~HH:MM:SS
     |-- leaf            |-- leaf            '-- leaf
     '-- leaf            '-- leaf
                                             --> next lecture: <topic>
```
One or two sentences: how to read the map, and the one idea that ties it together.

## Summary
3-6 sentences in plain words: what the lecture covered and why it matters.

## Key concepts
### <Concept> (~HH:MM:SS)
**In one line:** the idea in a single sentence a beginner understands.

```text
<ASCII picture of the idea: blocks and arrows, a waveform, an array layout,
 a decision tree, a before/after. Follow the diagram quality rules below.
 Max ~70 characters wide.>
```
**How it works:** 2-5 short sentences. Explain what the picture shows. Define any new term the first time it appears.
**Remember:** one memory hook (a short phrase, an analogy or a contrast).
![](frames/HH-MM-SS.png)   <- the frame that best shows it

### <Next concept> (~HH:MM:SS)
...

## Syntax and code
<code blocks, see the rules below>

## Gotchas
- Common mistakes, tool quirks, synthesizable vs. testbench-only distinctions the lecturer pointed out. Each one: what goes wrong + why + the fix.

## Recall sheet
Cover the right column and try to answer from memory.

| Cue | Answer |
|---|---|
| <keyword or question> | <short answer> |
(5-10 rows, covering every key concept)

## Added context
> Not from the lecture. Background or links that help, clearly separate from lecture content.

## Self-test
1. Question?
   <details><summary>Answer</summary>Answer.</details>
(exactly 5 questions)
````

### Writing style [FR-N10]
- **Plain words, short sentences.** Write for someone new to the topic who will read this weeks later. Define each term the first time ("a *net* is a connection between blocks, like a wire on a board").
- **Picture first, then words.** Every key concept gets at least one diagram in a ```text block (so the alignment survives), followed by text that explains it. The text must make sense on its own too.
- **Explain the why**, not only the what: why the rule exists, what breaks without it.
- **Contrasts as tables.** When the lecture compares things (A vs B vs C), add a Markdown table with one row per thing and the columns the lecturer used.
- **Memory hooks** are short and tied to the lecture's own words or examples. A hook is a memory aid, never a new fact.
- **Bold** the 1-3 key terms per concept, not whole sentences.

### Diagram quality rules
Diagrams are the part readers remember, so they must look like the lecturer's picture, not a sketch of it.
1. **Redraw the real thing.** If a frame shows a whiteboard/slide drawing (blocks, wires, a waveform, a table), redraw *that* drawing: same blocks, same labels, same wiring, same signal names. Never replace it with a generic "box -> box" summary. If the frames show code, name the signals exactly as the code does.
2. **Use box-drawing characters** (`┌ ┐ └ ┘ ─ │ ├ ┤ ┬ ┴ ┼ ► ◄ ▲ ▼`) inside ```text blocks. They are single-width in monospace and look far cleaner than `+ - |`. Plain ASCII is only a fallback.
3. **Boxes get labels inside, wires get labels on the line.** A block is a closed rectangle with its name inside. Label each wire/net where it leaves or enters a block (`t1`, `sel`, `cin`). Show direction with an arrowhead on every wire.
4. **Align on a grid.** Every `│`, `┐`, `┘` must sit in the same column as the character above/below it. Pad box rows to the same width. Use only spaces, never tabs.
5. **Size:** at most ~70 columns and ~22 lines. If the real drawing is bigger, draw the main path first and add a second diagram for the rest.
6. **One idea per diagram.** For a before/after or A-vs-B contrast, draw two small diagrams side by side or one above the other, with a caption line each.
7. **Add a legend** only when the diagram uses a convention that isn't obvious (for example `/` = bus width, `*` = clock).
8. **Check before saving.** After writing `notes.md`, re-read each diagram once as a reader: do the arrows meet the boxes, do the names match the code, is every line the same width? Fix before reporting.

Pick the shape that fits the idea. Examples of the quality expected:

```text
Block diagram (wires labelled, arrows on every wire)

           ┌──────────┐ t1(sum)   ┌──────────┐
 a ───────►│          ├──────────►│          ├────► s
 b ───────►│  HA  h1  │           │  HA  h2  │
           │          ├──┐   cin ►│          ├──┐
           └──────────┘  │ t2     └──────────┘  │ t3
                         │     ┌────┐           │
                         └────►│ OR ├◄──────────┘
                               └─┬──┘
                                 └──────────────────► c

Tree / taxonomy              Decision
  Data types                   size known at compile time?
   ├── 2-state                   ├─ yes ─► fixed array
   └── 4-state                   └─ no  ─► queue / dynamic

Timing (waveform)            Array / memory layout
  clk ─┐ ┌─┐ ┌─┐ ┌─         idx │ [0] │ [1] │ [2] │ [3] │
       └─┘ └─┘ └─┘          val │  5  │  9  │  2  │  7  │
  d   ═══X═════X═══
  q   ═════X═════X═         Flow / pipeline
                              generator ─► mailbox ─► driver ─► DUT
```

## 4. Accuracy rules
- [FR-N4] The transcript comes from speech recognition, so expect errors, especially for jargon at 2x speed ("always f f" → `always_ff`, "mail box" → `mailbox`, "cover group" → `covergroup`, "rack/rect" → `reg`). Correct them using the frames and your SystemVerilog knowledge. **Do not add topics the lecture did not cover.** Extra material goes only in *Added context*, and diagrams of extra material go there too.
- [FR-N5] **Code shown on screen is the source of truth.** Copy it exactly from the frame, including names, widths and comments, and say in the line before the block that it was copied from the slide. If the code is only spoken (no frame shows it), you may rebuild it, but the first line of that block must be:
  `// reconstructed from audio - verify against video`
- Diagrams redraw what the lecture showed or said (slides, whiteboard drawings, spoken explanations). If the lecturer drew a diagram, redraw it faithfully (see Diagram quality rules) before adding any simplification.
- [FR-N7] If a passage is unclear and the frames do not resolve it, write `> [unclear ~HH:MM:SS]` with your best short paraphrase. Do not guess.
- Timestamps in notes are capture-clock times (not video time at 2x). Keep the `~HH:MM:SS` form.

## 5. Update `sessions/index.md` [FR-N8]
The file sits in the session folder's parent. Create it if it is missing, using this header:

```markdown
# Lecture index

| Date | Lecture | Notes | Keywords |
|---|---|---|---|
```
Add (or replace, if the folder is already listed) one row:
`| YYYY-MM-DD | <title> | [notes](<folder name>/notes.md) | kw1, kw2, kw3 |`, with 3-5 keywords. Keep the rows sorted by date.

## 6. Optional: lint code [FR-N9]
If `verilator` or `iverilog` is on PATH (or Icarus is installed at `C:\iverilog\bin\iverilog.exe`), save each **synthesizable** snippet (module, always_ff/comb, interface) to a temp `.sv` file and run `verilator --lint-only -Wall <file>` (or `iverilog -g2012 -o NUL <file>`). Note the result under the code block (`Lint: clean` or the first error). Do not lint class-based, randomization, constraint or coverage code; under it, write `Check on EDA Playground (class/randomization/coverage code)`.

## 7. Report
Tell the user the path of `notes.md`, the frame and line counts used, and how many `[unclear]` and `reconstructed` markers there are. End `notes.md` with an HTML comment `<!-- notes-meta: ... -->` that records the same counts and the transcript corrections you made.

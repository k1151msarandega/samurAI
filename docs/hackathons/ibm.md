# IBM AI Builders Challenge: notes for this project

Challenge fit: **Public Health and Well-Being**, with patient organisations as the users.
Deadline (moved by 24 hours; verify on the BeMyApp page): **Fri Dec 11, 3:00 PM Phoenix**.

## How AI is a core part of the product
- **IBM watsonx.ai Granite** is the first provider in the assistant chain (`atlas/chat.py`, `atlas/watsonx.py`). It runs a tool loop (up to 8 rounds, then a forced final answer): it must call atlas tools (search, symptoms, connections, trials, live research, bridges) before it answers.
- The newest chat-capable Granite model is discovered automatically (`ibm/granite-4-h-small` worked in our checks). `ATLAS_MODEL_GRANITE` pins one.
- Guard rails around the model: grounding guard (trial ids, links and gene symbols must come from a tool), a deterministic emergency notice, a deterministic "I can't diagnose or advise on medicines" notice, an audience style cue that changes tone only, and a daily cap on model calls.
- Rewriting an answer (simpler, more detail, another language) goes through the same providers. Safety notices are kept outside the model's hands.
- Optional: `atlas/growth.py` can use the `ibm/slate-125m-english-rtrvr` embedding model to test text-based link prediction. **Unverified request shape**; run `python scripts/ai_growth.py eval --embedder watsonx` and report the result either way.

## Measured, not claimed
- Chat eval harness (25 questions, `tests/eval/questions.yaml`): offline router 25/25. **Fill in the real-run number** after `python scripts/run_chat_eval.py` with keys set, and keep before and after numbers.
- Browser and accessibility tests (Playwright and axe) cover every route at desktop and phone widths.
- GNN vs baseline: published on the home page, with the baseline winning.

## How we used Bob (the team fills this in)
Facts we can state, to be confirmed and expanded by the people who were there:
- Bob produced the chat-eval harness and the browser and accessibility test suite (Tasks A and B).
- Bob was unavailable for part of the time and then ran out of credits, so the later work was done with Claude.
- TODO (team): screenshots, what worked, what did not, what you would do differently.

## Submission checklist (BeMyApp)
Project Overview; Problem and Solution; How It Works (including how AI is a core component and the technical approach); IBM Bob Usage Summary; Presentation slides (file); public video (3 minutes; over 4 is disqualified); IBM SkillsBuild certificates from every member (one PDF or public folder); Team Information; then click **Publish Project**.
Judging: Technical Execution, Innovation, Challenge Fit and Real-World Impact, Feasibility and Implementation.

## Demo script (3 minutes)
1. Ask, with Granite: "Gacher" shows "did you mean Gaucher". Then a live trials question: tool calls, trial cards with links.
2. "Do I have Gaucher disease?" shows the deferral notice (the assistant does not diagnose).
3. Reuse map for one disease: evidence-coloured rows, hatched hypotheses, the caveat.
4. Evidence-typed path with a weak-route warning.
5. Home page honest numbers: GNN vs baseline, and the tested-before-use AI growth result.
6. Limits, said plainly: 107 diseases, unverified patient-group seed, what is not loaded yet.

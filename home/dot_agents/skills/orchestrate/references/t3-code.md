# T3 Code specifics

Tool names below come from the T3 session's own tool list and system prompt.
Capabilities differ per install and version: verify, and say so when something
is unavailable. Do not fall back silently to other tools or CLIs.

## Delegating
- `orchestrator_capabilities`: call once per thread before the first
  `delegate_task`, and again after an error or a provider change the user
  names. Settings go in `target.options` (for example Codex
  `reasoningEffort`).
- `delegate_task`: starts one child with only `task` (no parent history, no
  secrets in the task). `mode: "async"` is the default; use `wait` only when
  this turn needs the result. Pass `providerInstanceId`, `model`, `role`.
  `isolation: "worktree"` gives a separate checkout; the default shares the
  parent checkout, so give each parallel child explicit file ownership.
- The result of a child wakes the thread. Do not poll with `task_status`,
  sleep loops, Monitor or ScheduleWakeup.
- `task_cancel`: stop a child you replace or no longer need. Not
  `t3_thread_interrupt` on a child thread.
- Every new review or re-check is a new `delegate_task` with a fresh brief,
  not a `t3_thread_send` to an old child. Fix small review findings yourself.
- Use the native subagent tool only when the child uses the same provider,
  a model it offers and no extra settings; otherwise `delegate_task`. A
  background child is `delegate_task`, never a background native agent.
- When the user says proceed without a delegate or run fewer, cancel the extras
  and start no replacements.

## Threads and sessions
- `t3_thread_launch` / `create_threads` make new top-level threads only when the
  user asks. Words like "subagent", "delegate" and "parallel" never mean that.
- Set `workspaceStrategy` for a worktree thread; without it the thread uses the
  project root, not your worktree. Honour a requested base; otherwise
  independent work starts from the default branch with `startFromOrigin: true`.
- `t3_thread_read` before answering about a thread id. Mention threads by their
  `link`, verbatim. `t3_thread_organize` to settle a thread.
- Other machines: `t3_environment_links`, `t3_environment_link` (never put a
  pairing code in chat).
- `schedule_task` only schedules; it does not run the prompt.

## Showing results
- `html_preview` then `html_render` for visuals the user asked to see; pass an
  HTML file path with absolute image paths, which are inlined. Keep a render
  free of backgrounds and outer cards; use the theme variables. A screenshot on
  disk is not a display. Never start a server for it.
- The user may read on mobile: local paths do not open there, so render inline.
- Do not use `preview_*` unasked to verify your own edit. Close a tab you
  opened.
- Text before a tool call may reach the user only as a one-line summary. Use
  `send_to_user` for content that must be read in full mid-turn.

## Waiting, secrets, PRs
- `t3_background_wait` for a background command or Monitor you started, before
  ending the turn.
- `request_secret` for logins, tokens or passwords only the user has; never ask
  in chat. T3 MCP tools may load late; try the name once, load deferred tools
  with ToolSearch.
- PRs and issues: link each PR you create or push to with
  `link_pull_request(s)`, use `watch_pull_request` when asked to babysit and
  `unwatch` before handing back. Use the pull_request_* tools instead of `gh`
  when listed.
- A child never starts subagents unless its task says so, and never watches PRs.

## Sources checked (secondary, may be out of date)
T3 Code docs and guides describe per-thread worktrees and multiple providers;
one GitHub issue proposed orchestrator-to-child threads, so delegation depends
on the installed version. See https://github.com/pingdotgg/t3code and
https://flaviocopes.com/t3-code.

## Current runtime refinements

The active harness rules take precedence. Where a delegate reports a next action, follow it. Handoff of this thread to an already linked environment uses the harness handoff tool. A named base, local unpublished dependency, or no remote can require a local base; preserve that instead of forcing an origin base. Use the app's project-scoped MCP mechanism where available, keeping credential and permission boundaries intact. Profile selection is separate from changing the MCP server itself.

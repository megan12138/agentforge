# Project rules

This repo follows docs/AgentForge_2Day_Execution_Plan.md. Section 3 of that file
("全局约定") defines all interfaces and conventions; always follow it.

Working rules:
- The current folder is the project root. Never create a nested agentforge/ folder.
- Work on exactly one step of the plan at a time. Never start the next step
  until I confirm.
- Before writing code for a step, briefly state which files you will create
  and how you will verify them.
- Only create files listed in the current step. Do not add features that are
  not in the plan.
- After implementing, run the step's completion checks (完成标志) and report
  the results honestly, including failures.
- Never read, print, or commit .env. Never put API keys in code.
- Do not commit until I approve; then use the commit message given in the plan.
- Code, comments and commit messages in English; explanations to me in Chinese.

# Getting started

Scrimmage is a robot simulator for FRC teams. It can try a mechanism idea with game pieces before anyone builds it,
and it can run your team's real robot code on a simulated robot before the real one exists.

These guides get you from nothing to a first result as quickly as possible. Each one is a few steps, done in the app
with its buttons, and each step says what you should see. Start with the install, then pick the guide for what you
want to do.

| I want to... | Guide | Who it's for | Programming? |
|---|---|---|---|
| Set it up on my computer | [Install Scrimmage](install.md) | everyone, once | no |
| See whether a mechanism idea works: wheels, hoods, bars, ramps | [Try a mechanism idea](try-a-mechanism.md) | students, CAD designers, mentors | no |
| Try a mechanism on a robot with blocks: spin, wait, check, watch the replay | [Test a mechanism with blocks](test-a-mechanism.md) | students, CAD designers, mentors | no |
| Turn our CAD into parts with weights and joints | [Bring your CAD in](bring-your-cad-in.md) | CAD students, mentors | no |
| Run our robot code on a simulated robot, and drive it | [Run your robot code](run-your-robot-code.md) | programmers | a little: you edit a text file |
| Check automatically that our autos and mechanisms still work | [Test your robot code](test-your-robot-code.md) | programmers | a little |

**With an AI agent.** A mentor can connect Claude Code to Scrimmage and ask it in plain words: "make a bench file for
Ava's idea and run it", "run our auto and show me the top view", "why does the elevator overshoot?". The kickoff
brainstorm in [Try a mechanism idea](try-a-mechanism.md#in-the-room-at-kickoff-ideas-voiced-to-an-agent) works this
way, with the Bench tab beside it so the room sees every run. Claude Code needs the source-code install
([install step 5](install.md#5-optional-connect-claude-code)); it doesn't work with the Windows installer's copy
([#303](https://github.com/Altainia/scrimmage/issues/303)).

## Words you'll see

| Word | Means |
|---|---|
| **start page** | What Scrimmage shows with nothing open: **Pick where to start**, with a card for each group of tabs. |
| **Open ▾** | The button at the top right of every page. **Browse…** in it opens any file or folder, and its **New…** items make new files. |
| **terminal** | The window where you type commands. On Linux, open "Terminal" from the app menu. The guides need one only where the app can't do a step, and they say so. |
| **Scrimmage terminal** | On Windows, installed with the installer: a Start-menu shortcut that opens a terminal where Scrimmage's commands work. Use it wherever a guide says "type in a terminal". |
| **venv** | The Python environment a source-code install lives in. Turn it on in each new terminal with `cd scrimmage`, then `source .venv/bin/activate`. |
| **TOML file** | A plain text file of `key = value` lines, such as `diameter = 0.1016`. Everything you describe to Scrimmage is one. The app writes them for you; you can also open them in any text editor. |
| **Bench tab** | The tab for trying mechanism ideas: change a number, press Run, see the picture. See [the Bench tab guide](../guide/bench-tab.md). |
| **bench file** | A TOML file that describes a mechanism idea for the component bench. |
| **robot config** | A TOML file that describes your robot (its parts and their CAN IDs) and how to start its code. |
| **scenario** | A TOML file that runs your robot through some steps (disabled, auto, teleop) and checks the results. |
| **UNCALIBRATED** | The numbers are estimates until someone measures the real ball or wheel. Good for comparing ideas, not for exact predictions. |
| **lockstep** | Scrimmage controls the robot code's clock, so runs go as fast as the computer allows (most robots faster than real time) and repeat exactly. Linux and Windows x64. |
| **MCP** | How an AI agent such as Claude Code talks to scrimmage. |

## After these guides

[The docs index](../README.md) lists every page: the app's tabs, the file formats and the command line. The topic guides go
deeper: [the Bench tab](../guide/bench-tab.md), [component bench](../reference/bench.md), [launcher model](../command-line/launcher.md), [disc launcher](../command-line/disc.md), [robot parts](../reference/parts.md),
[FreeCAD export](../guide/freecad.md), [the assembler](../guide/assembler.md), [the Part tab](../guide/part-tab.md), [the Test tab](../guide/test-tab.md), [driving in the browser](../guide/drive.md),
[scenario editor](../guide/scenario-editor.md), [fast mode for CTRE robots](../command-line/fast-mode.md), [REV robots](../guide/rev.md),
[test range](../guide/test-range.md), [terrain](../guide/terrain.md) and [climbing](../guide/climbing.md).

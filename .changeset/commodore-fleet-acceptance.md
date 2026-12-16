---
"jasonbuffin-skills": minor
---

commodore: inside an Admiral ship, a run that uses Copilot or Codex reads the fleet's risk acceptance (`admiral risks`, through the new `scripts/fleet-acceptance.py`) instead of asking about Copilot's sandbox every time. With the risks accepted it doesn't ask; without acceptance it stops before launching anyone and points at Admiral's Accept sheet; under autopilot the run ends `partial`, and `/commodore resume` checks the acceptance again. Codex "Known limits" that no accepted risk names are still asked, and outside a ship the question is unchanged.

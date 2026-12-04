# pa-skills

Hermes Agent skills for pa1, Kyle's personal-assistant host. They are not Claude Code skills: do not install them
into `~/.claude/skills`.

| Skill | What it does |
|---|---|
| [phone](phone/SKILL.md) | Drives the agent's Android phone over adb: SMS, open an app, screenshots, `phone.sh home`. `scripts/phone_ui.py` is the screen helper the other two import. |
| [pinduoduo-product-search](pinduoduo-product-search/SKILL.md) | Searches Pinduoduo on the phone and reports the best-value listings. |
| [carousell-deal-hunting](carousell-deal-hunting/SKILL.md) | Sweeps Carousell categories on the phone for fresh like-for-like bargains from genuine sellers. |

## How they reach pa1

The sovrin repo pins a commit of this repo (`PA_SKILLS_COMMIT` in `hosts/pa1/pa1.conf`). Its `deploy.sh` exports
`pa-skills/` at that commit from the clone on as1 and installs it on pa1: `phone` into `~pa/.hermes/skills/phone`
(Hermes adds its own notes beside it), the other two root-owned and read-only. A change here reaches pa1 only
after sovrin's pin moves to the new commit and pa1 is deployed.

## Rules

- Test before committing: `bash pa-skills/tests/run.sh` (needs bash, Python 3 and shellcheck).
- This repo is public. No account names, phone numbers, addresses, private IPs, tailnet names or tokens,
  anywhere; the test's personal-data scan checks for them. Fixtures in `tests/fixtures/` are fake.
- Hermes runs the scripts on pa1 as an untrusted agent. Keep them free of credentials and of anything that widens
  what the phone or pa1 can reach.

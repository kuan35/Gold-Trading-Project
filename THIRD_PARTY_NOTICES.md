# Third-party notices

- Lightweight Charts is provided by TradingView under Apache-2.0. Preserve the
  attribution/logo and the installed package's LICENSE/NOTICE when distributing
  built artifacts. This project does not include TradingView Advanced Charts.
- React and the remaining npm/Python packages retain their own licenses. Install
  via the supplied dependency files/lock rather than copying node_modules or a
  developer's virtual environment into the repository.
- Codex and Claude Code are separately installed official tools, subject to their
  own terms and account limits. They are not included in Gold Desk's MIT grant.
- cTrader Open API/SDK and broker data remain subject to their respective terms.
- Pillow (MIT-CMU / HPND license) draws the local candle chart image that the
  official Claude/Codex CLIs read; it is installed from requirements.txt.

The package lock lists exact JavaScript dependencies. Re-distributors should
retain and review the licenses shipped with the dependency versions they build.

- The peer UI shell uses Motion, cmdk and Sonner (MIT). Playwright is a development-only test dependency (Apache-2.0). Preserve installed license files. Inter, Noto Sans TC and JetBrains Mono retain their font licenses; offline execution uses system fallbacks.

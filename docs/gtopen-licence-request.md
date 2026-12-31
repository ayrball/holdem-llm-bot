# Draft: licence request to the GTOpen author

> Not needed any more (2026-12-25): the author added an Apache 2.0 licence. Kept as a record.

Post as a GitHub issue on MatthewPDingle/GTOpen (the owner of this project should post it, not an automation).

---

**Title:** Could you add a LICENSE file?

Hi, thanks for GTOpen. I'm building a non-commercial, local heads-up poker research project (an LLM policy
trained from solver output) and your CUDA engine is the only open solver I've found that solves a 200bb
flop tree in under 30 s on a consumer GPU. On an RTX 5070 Ti your `bench_spot.json` reaches 0.28% of pot in
10 s, and a 1.5M-node 200bb single-raised-pot tree solves in 11 to 26 s, versus 260 s for the same tree on
16 CPU threads with your i16 engine. Nice work.

The repository has no LICENSE file, which legally makes it all-rights-reserved, so I can only evaluate it
locally and cannot depend on it, build on it, or share results that include it. Would you be willing to add
a licence (MIT, Apache-2.0, or AGPL-3.0 like postflop-solver would all work for me)? If you prefer to keep
it source-available only, a short statement of permitted use would also help.

I'm happy to contribute back: a headless JSON node-dump binary and a Windows/NVRTC build note are things I
needed and could send as a PR.

Thanks.

# Security policy

## Scope

`mw5opt` runs locally and has no network service, credentials or user accounts.
Its attack surface is the code that handles files, since `mw5-data` reads the game's pak file, decodes the assets in it, and writes the extracted assets and the decoded data to folders on the user's machine.
A security problem is, for example, a crafted pak or asset that makes `mw5-data` read or write outside the folders the user gave it, or run code, or a threat to the integrity of the repository and of the packages we build from it.
`pak.extract` refuses any entry whose path would leave the extraction folder.

## Reporting a vulnerability

Open a [GitHub issue](https://github.com/meneguzzi/MW5-Stats/issues/new/choose) with a description and, if possible, a minimal reproduction.
If public disclosure before a fix would be risky, say so at the top of the issue and keep technical details minimal until a maintainer responds.
Expect an acknowledgement within a few days, since we maintain this small project alongside other work.

## Not in scope

A wrong build or figure, or a game release that `mw5-data` cannot read, is a correctness problem; please use the *Wrong result* or *Bug* issue form instead.

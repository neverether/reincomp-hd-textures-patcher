# HD texture patcher for re[in]comp and Bunker

Installs the [HD texture packs](https://nierblackbox.pages.dev/textures/) for [re\[in\]comp](https://github.com/veritr1x/reincomp) and [Bunker](https://github.com/veritr1x/bunker) directly on a Windows PC, instead of through the server.

Packs added to a server are downloaded by every device that connects to it, including phones and the Steam Deck. Use this patcher if you play on several devices and only want HD textures on your PC. It doesn't change the server or your other devices.

Requires the Global version of re[in]comp for Windows.

- Converts the textures in advance, instead of the first time the game loads them
- Optional BC7 compression: about half the disk space and a quarter of the video memory for most textures, with slight quality loss. Takes about as long as without compression.
- Can be stopped and resumed
- Packs can be removed individually or all at once

## Use

1. Download the packs you want from the [HD textures page](https://nierblackbox.pages.dev/textures/) (40.6 GB for all five). Skip its steps for adding them in Pod Programs.
2. Put `HD-Textures.cmd`, `HD-Textures.py` and `HD-Textures-checksums.json` next to the game's `.exe`.
3. Close the game, run `HD-Textures.cmd` and follow the prompts.

With BC7, all five packs need about 75 GB of disk space and take about 25 minutes on a Core i7-12700K.

Run it on each PC that should have HD textures. If you only play on one PC, follow the instructions on the HD textures page instead.

## How it works

The game downloads its original phone files from the server. The first time it loads one, the player converts it for PC and saves the result in `.bunker-player\data\desktop-bundles-v2`, named after the SHA-256 checksum of the original file. After that, it opens the converted copy.

The patcher converts the files from the HD packs in the same way and saves them under the names the player looks for. `HD-Textures-checksums.json` lists the checksums of the originals.

- **Downloads:** the game still downloads the original files, but they are stored in a different folder and don't overwrite the HD textures.
- **Removing packs:** the patcher deletes its files, and the player converts the originals again when it needs them.
- **Changed files:** if the server sends a different version of a file, for example because the HD packs were also added there, its checksum no longer matches. The player then converts and uses the server's version.

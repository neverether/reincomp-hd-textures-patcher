# HD texture patcher for re[in]comp and Bunker

Installs the [HD texture packs](https://nierblackbox.pages.dev/textures/) for [re\[in\]comp](https://github.com/veritr1x/reincomp) and [Bunker](https://github.com/veritr1x/bunker) directly on a Windows PC, instead of through the server.

Packs added to a server are downloaded by every device that connects to it, including phones and the Steam Deck. Use this patcher if you only want HD textures on your PC, or if you want them compressed. It doesn't change the server or your other devices.

Requires the Global version of re[in]comp for Windows.

- Converts the textures in advance, instead of the first time the game loads them
- Three formats to choose from:
  - **BC7** (recommended): about half the disk space and a quarter of the video memory for most textures, with slight quality loss. Takes about as long as without compression.
  - **DXT**: the format the player uses for its own textures since version 1.12.0. Smallest and about twice as fast to convert, but the quality loss is easier to see. Like in the player, some menu images and illustrations stay uncompressed.
  - **Uncompressed**: same quality as the packs
- Can be stopped and resumed
- Packs can be removed individually or all at once

## Use

1. Download the packs you want from the [HD textures page](https://nierblackbox.pages.dev/textures/) (40.6 GB for all five). Skip its steps for adding them in Pod Programs.
2. Put `HD-Textures.cmd`, `HD-Textures.py` and `HD-Textures-checksums.json` next to the game's `.exe`.
3. Close the game, run `HD-Textures.cmd` and follow the prompts.

All five packs take about 25 minutes on a Core i7-12700K with BC7.

Run it on each PC that should have HD textures.

After updating the player, check the [changelog](CHANGELOG.md) for a new version of the patcher.

It also works if the server and the game are on the same PC. Adding the packs in Pod Programs is simpler, but the textures are then converted the first time the game loads them. Since version 1.12.0 the player uses DXT for that. Don't use both for the same packs, because the game would use the server's version.

## Disk space

| Pack | Download | BC7 | DXT (estimate) | Uncompressed (estimate) |
|---|---|---|---|---|
| UI | 10.1 GB | 19.2 GB | 17 GB | 35 GB |
| Characters | 5.7 GB | 10.3 GB | 5 GB | 19 GB |
| Field | 8.6 GB | 15.8 GB | 9 GB | 32 GB |
| Battle | 10.5 GB | 19.4 GB | 11 GB | 36 GB |
| Story art | 5.6 GB | 9.6 GB | 11 GB | 18 GB |
| **Total** | **40.6 GB** | **74.3 GB** | **about 52 GB** | **about 140 GB** |

The downloads are smaller because they use a phone texture format (ASTC) that the PC player can't use directly. You can delete them after installing, but you need them again to remove a single pack or change its compression. Removing all packs works without them.

## BC7 comparison

One texture from each pack. Each image is a 256x256 pixel crop at 2x, taken from the part of the texture that BC7 changed most.

| Uncompressed | BC7 |
|---|---|
| **UI** (library artwork): 3.9 MB on disk, 16.8 MB video memory | 1.9 MB on disk, 4.2 MB video memory |
| ![UI texture, uncompressed](images/ui-uncompressed.png) | ![UI texture, BC7](images/ui-bc7.png) |
| **Characters** (costume): 9.7 MB on disk, 22.4 MB video memory | 4.8 MB on disk, 5.6 MB video memory |
| ![Characters texture, uncompressed](images/characters-uncompressed.png) | ![Characters texture, BC7](images/characters-bc7.png) |
| **Field** (machinery): 8.1 MB on disk, 22.4 MB video memory | 4.2 MB on disk, 5.6 MB video memory |
| ![Field texture, uncompressed](images/field-uncompressed.png) | ![Field texture, BC7](images/field-bc7.png) |
| **Battle** (enemy scales): 12.9 MB on disk, 22.4 MB video memory | 5.1 MB on disk, 5.6 MB video memory |
| ![Battle texture, uncompressed](images/battle-uncompressed.png) | ![Battle texture, BC7](images/battle-bc7.png) |
| **Story art** (story scene): 7.5 MB on disk, 16.8 MB video memory | 3.6 MB on disk, 4.2 MB video memory |
| ![Story art texture, uncompressed](images/story-art-uncompressed.png) | ![Story art texture, BC7](images/story-art-bc7.png) |

## How it works

The game downloads its original phone files from the server. The first time it loads one, the player converts it for PC and saves the result in a cache folder in `.bunker-player\data`, named after the SHA-256 checksum of the original file. After that, it opens the converted copy.

The patcher converts the files from the HD packs in the same way and saves them under the names the player looks for. `HD-Textures-checksums.json` lists the checksums of the originals.

- **Downloads:** the game still downloads the original files, but they are stored in a different folder and don't overwrite the HD textures.
- **Removing packs:** the patcher deletes its files, and the player converts the originals again when it needs them.
- **New cache folder:** updating the player from 1.11.0 or changing **Display → Texture compression** changes the cache folder. Run the patcher again to move the HD textures there.
- **Changed files:** if the server sends a different version of a file, for example because the HD packs were also added there, its checksum no longer matches. The player then converts and uses the server's version.

# Changelog

## 2026-12-30

Support for re[in]comp 1.15.0 and later. Replace the patcher's files with the new ones and run `HD-Textures.cmd` again to get the HD textures back.

- Fixed: HD textures were no longer used, because re[in]comp 1.15.0 changed the cache folder again. The patcher moves them there without converting them again.
- Fixed: with DXT, dark parts of some stages could have a green tint. If you use DXT, add the Battle and Field packs again. Only the affected files are converted. BC7 and uncompressed textures don't have this problem.
- If a future player version changes the folder again, the patcher tells you to check for a new version.

## 2026-12-27

Support for re[in]comp 1.12.0 and later. If you installed HD textures with an earlier version of the player, replace the patcher's files with the new ones and run `HD-Textures.cmd` again after updating the player.

- Added: DXT, the format the player uses for its own textures since 1.12.0. It needs less disk space than BC7 and converts about twice as fast, but the quality loss is easier to see. BC7 is still the default.
- Fixed: HD textures installed before the update were no longer used, because the player now has a different cache folder. The patcher moves them there without converting them again.
- Fixed: adding packs failed with an error for every file that contains textures.
- Run the patcher again after changing **Display → Texture compression** in the player, because that also changes the cache folder.

re[in]comp 1.11.0 still works.

## 2026-12-26

First release.

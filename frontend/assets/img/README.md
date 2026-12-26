# Images to save into this folder

Save the four images you sent me into this folder, with **exactly these
filenames**. The pages already point at them.

| Filename | Which image | Used on |
|---|---|---|
| `campus-hero.jpg` | The aerial photo of the campus (green trees, buildings) | Landing page hero background |
| `unizulu-logo.png` | The UNIZULU crest. **Use a version with a transparent background** if you have one, white or full-colour | Navigation bar and the hero |
| `auth-side.jpg` | The library / computer lab photo from the login screenshot | Left panel of register, login and password-reset pages |
| `favicon.jpg` | A small square crop of the crest, 64×64 or larger | Browser tab icon |

## Two traps that have already caught us once

**1. Windows adds the real extension on top of the name you type.**
Because File Explorer hides known extensions by default, saving a `.jpeg` as
`campus-hero.jpg` produces `campus-hero.jpg.jpeg` — and the page then shows
nothing. Turn extensions on before saving: File Explorer → **View** → tick
**File name extensions**. Then check the names here match the table above
exactly.

**2. The photos currently here are thumbnails.**

| File | Size now | Should be |
|---|---|---|
| `campus-hero.jpg` | 328 × 220 | at least **1920 × 1080** |
| `auth-side.jpg` | 280 × 220 | at least **1200 × 1600** |

A 328px-wide image stretched across a full-screen hero is being enlarged
roughly six times, which normally looks blocky. The CSS works around it with a
small blur under a heavy teal wash, so it currently looks like a soft
photographic background rather than a broken one — but that is a rescue, not a
fix. Replace them with full-size photographs from the UNIZULU website or the
university's media office and the hero becomes genuinely sharp. When you do,
the `filter: blur(3px)` lines in `home.css` and `auth.css` can come out.

## If a file is missing

Nothing breaks. Every image has a CSS fallback:

- `campus-hero.jpg` missing → the hero shows the deep teal gradient on its own,
  which still looks finished.
- `unizulu-logo.png` missing → a gold circle with the letters **UZ** appears in
  its place.
- `auth-side.jpg` missing → the auth panel shows a gradient.

So you can build and demo before the images are in, and they will simply
appear once you save them.

## Getting the logo with a transparent background

The crest on a dark navy square (the third image you sent) has a background
baked into it. On our teal hero that square will show as an obvious dark box.
Two options:

1. Download the crest from `unizulu.ac.za` — the site uses a transparent PNG.
2. Remove the background with any free tool (remove.bg, Paint 3D's magic
   select, Photopea) and save as PNG, not JPG. JPG cannot store transparency.

## A note on using these images

The campus photograph and the university crest belong to the University of
Zululand. Using them in a student project for a UNIZULU module is normal, but
say so in your documentation — that the branding is the university's and is
used for an academic project — rather than leaving it unmentioned.

# Profile README Contract

The profile README is a compact public workbench, not a résumé or project-status dashboard.

## Authority

`profile.toml` owns the name, title, buttons, selected projects, and smaller projects. The renderer owns the SVG assets and the marked README regions. Prose outside the markers remains human-authored.

Run the renderer after changing the manifest:

```bash
python3 tools/render_profile.py
```

Use `--check` in validation. It must never write files in that mode.

## Structure

Keep these parts in order:

1. A generated hero with the name, the title, and the website's planet of servers.
2. One short paragraph that matches the website's introduction.
3. Generated buttons for contact, the website, LinkedIn, and the MoiricDev organization.
4. A generated table of selected public projects, with a link to MoiricDev above it and smaller projects in one line below it.
5. A collapsed section, "The technical version," for tools and working habits.
6. One closing line that links to the website and its source.

## Content Rules

- Keep the rendered, human-readable README between 150 and 250 words.
- Match the website's title and introduction. Change the website first, then this page.
- Give each selected project a direct link and one sentence about what it does.
- Keep paused work and private repositories off the project list.
- Keep direct email addresses, phone numbers, and résumé files out of this public repository. The contact button leads to the website.
- Keep client names, operational metrics, certifications, provider criticism, and unverified impact claims out of the README.
- Name a tool in the collapsed section when it sees regular use, and keep the list to one line for each row.
- Let each repository own its detailed and changing status.

## Visual Rules

- Use the website's color tokens and line drawings, as recorded in the renderer.
- Render each asset in a dark and a light version, and switch between them with a `picture` element.
- Keep the hero legible at phone width. Set no text in it below 31 units on the 1000-unit canvas.
- Include a title in each SVG that carries meaning, a description in the hero, and alternative text in the README.
- Animate the hero with CSS keyframes inside the SVG. Keep the movement slow and small, and turn it off for visitors who ask for reduced motion.
- Start each movement from the still drawing, with no negative delays. Apps that show one frame then show a finished picture.
- Draw buttons as keys: an outlined face, a thicker lower edge, one small line drawing, and one size for the whole row. Yellow marks the contact button alone.
- Keep the buttons and icons still.
- Do not use scripts, SMIL animation, external resources, or embedded HTML in SVGs.
- Do not load third-party badges or statistics.

## Checks

Run:

```bash
python3 tools/render_profile.py --check
python3 -m unittest discover -s tests -v
vale README.md PROFILE_README_SPEC.md DEPLOY.md
```

Vale must report no errors, warnings, or suggestions before publication.

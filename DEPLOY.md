# Profile and Website Surfaces

The public presence has three distinct parts.

| Surface | Purpose | Authority |
| --- | --- | --- |
| `kmosoti/kmosoti` | GitHub profile README, manifest, renderer, and profile-owned assets | Authoritative for the GitHub profile |
| `kmosoti/kennedy-mosoti-dev` | Website source, build logic, design tokens, and deployment | Authoritative for website implementation |
| `kennedy.mosoti.dev` | Published personal website | Authoritative public website |

The old `kmosoti.github.io` deployment is not an authoritative source or portfolio. If retained, it should contain nothing but a minimal redirect to `kennedy.mosoti.dev` so old links continue to resolve.

## Profile Publication

Change factual profile data in `profile.toml`, then regenerate and check the committed output:

```bash
python3 tools/render_profile.py
python3 tools/render_profile.py --check
python3 -m unittest discover -s tests -v
vale README.md PROFILE_README_SPEC.md DEPLOY.md
```

The GitHub Actions workflow repeats these checks and cannot write to the repository. It reports drift but never commits generated files.

Publish all profile changes from this repository. Website deployment must not push into the profile repository.

## Website Publication

All website design and implementation changes begin in `kennedy-mosoti-dev`. The profile's colors and drawings follow that repository's `tokens.css` and `art.rs`. When those files change, update the palette and drawings in `tools/render_profile.py` to match.

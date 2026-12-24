"""The looks a picture in an adventure can have.

A story names one, and a scene may name another: the look follows what happens.
To add a look, add a line here; the story check knows it at once.
"""

LOOKS = {
    # Calm, funny and friendly scenes, and good endings.
    "storybook": (
        "Painted storybook fantasy illustration. Warm light, cool blue shadows, "
        "visible brush strokes."
    ),
    # Big fights and dangerous places.
    "dark": (
        "Dark realistic fantasy oil painting, dramatic cinematic light, heavy shadows, "
        "rich texture, serious and dangerous mood."
    ),
}
DEFAULT_LOOK = "storybook"

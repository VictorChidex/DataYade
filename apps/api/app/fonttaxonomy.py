"""The font classification: every category of the typography brief (A–K, 160 entries, duplicates merged), and how a
font is placed in each from real data only:

- `cats`: Google Fonts' main category (SERIF, SANS_SERIF, DISPLAY, HANDWRITING, MONOSPACE);
- `tags`: Google Fonts' style tags (tags/all/families.csv: "/Serif/Didone", "/Theme/Blackletter", "/Expressive/Futuristic"
  with a score 0–100); a font is in the class when it has any listed tag at or above `min` (default 1);
- `all_tags`: tags that must ALL be present (at their `min`), for classes that are a combination;
- `subsets` / `scripts`: language coverage, for the cultural classes;
- `names`: words in the family name (e.g. "Condensed", "Stencil"), checked as whole words;
- `axes`: variable-font axes (e.g. "wdth" with a range that narrows or widens).

`kind` is "typeface" (a class of real fonts) or "effect" (a visual treatment, such as neon or chrome: these are built as
text effects and presets, never as pretend font files). An effect class can still list fonts drawn that way (shaded,
inline) through its rules. A class whose rules find no font in the library shows 0, honestly.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Klass:
    key: str
    label: str
    group: str
    kind: str = "typeface"
    cats: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    all_tags: tuple[str, ...] = ()
    min: int = 1
    subsets: tuple[str, ...] = ()
    names: tuple[str, ...] = ()
    axes: tuple[str, ...] = ()            # "wdth<100" (can narrow), "wdth>100" (can widen), "wght", "slnt", "opsz"…
    also: tuple[str, ...] = field(default=())   # other class keys whose fonts are included (umbrella classes)
    exclude: tuple[str, ...] = field(default=())   # tags that rule a font out (score 50 or more)
    both: bool = False                    # the font must match the category AND the axes rule (not either)


GROUPS = {
    "A": "Traditional and professional",
    "B": "Artistic and fancy",
    "C": "Display and expressive",
    "D": "Vintage and historical",
    "E": "Gothic and dramatic",
    "F": "Modern, technological and futuristic",
    "G": "Playful and entertainment",
    "H": "Street and urban",
    "I": "Three-dimensional and special effects",
    "J": "Natural and organic",
    "K": "Cultural and multilingual",
}

E = "effect"
CLASSES: tuple[Klass, ...] = (
    # A. Traditional and professional
    Klass("serif", "Serif", "A", cats=("SERIF",)),
    Klass("sans-serif", "Sans Serif", "A", cats=("SANS_SERIF",)),
    Klass("slab-serif", "Slab Serif", "A", tags=("/Slab/Humanist", "/Slab/Geometric", "/Slab/Clarendon")),
    Klass("transitional-serif", "Transitional Serif", "A", tags=("/Serif/Transitional", "/Serif/Scotch")),
    Klass("old-style-serif", "Old Style Serif", "A", tags=("/Serif/Old Style Garalde", "/Serif/Humanist Venetian")),
    Klass("modern-serif", "Modern Serif", "A", tags=("/Serif/Modern",)),
    Klass("didone", "Didone", "A", tags=("/Serif/Didone", "/Serif/Fat Face")),
    Klass("humanist-sans", "Humanist Sans Serif", "A", tags=("/Sans/Humanist",)),
    Klass("geometric-sans", "Geometric Sans Serif", "A", tags=("/Sans/Geometric", "/Sans/Superellipse")),
    Klass("neo-grotesque", "Neo-Grotesque", "A", tags=("/Sans/Neo Grotesque",)),
    Klass("grotesque", "Grotesque", "A", tags=("/Sans/Grotesque",)),
    Klass("monospaced", "Monospaced", "A", cats=("MONOSPACE",), tags=("/Monospace/Monospace",)),
    Klass("condensed", "Condensed", "A", names=("condensed", "narrow", "compressed", "cond"), axes=("wdth<100",)),
    Klass("extended", "Extended", "A", names=("expanded", "extended", "wide"), axes=("wdth>100",)),
    Klass("rounded-sans", "Rounded Sans Serif", "A", tags=("/Sans/Rounded",), names=("rounded",)),
    # B. Artistic and fancy
    Klass("fancy", "Fancy Fonts", "B", tags=("/Expressive/Fancy",), min=40),
    Klass("decorative", "Decorative Fonts", "B", cats=("DISPLAY",), tags=("/Expressive/Artistic",), min=40),
    Klass("ornamental", "Ornamental Fonts", "B", tags=("/Theme/Inline", "/Theme/Tuscan", "/Theme/Art Nouveau", "/Theme/Shaded"), names=("ornament", "ornaments", "deco")),
    Klass("calligraphy", "Calligraphy", "B", tags=("/Script/Formal",)),
    Klass("modern-calligraphy", "Modern Calligraphy", "B", all_tags=("/Script/Formal", "/Expressive/Playful"), min=30),
    Klass("traditional-calligraphy", "Traditional Calligraphy", "B", all_tags=("/Script/Formal", "/Expressive/Sophisticated"), min=30),
    Klass("brush-lettering", "Brush Lettering", "B", tags=("/Theme/Brush",)),
    Klass("handwritten", "Handwritten", "B", cats=("HANDWRITING",), tags=("/Script/Handwritten",)),
    Klass("signature", "Signature Fonts", "B", names=("signature", "autograph"), all_tags=("/Script/Handwritten", "/Expressive/Sophisticated"), min=40),
    Klass("cursive", "Cursive", "B", tags=("/Script/Formal", "/Script/Informal", "/Script/Upright Script")),
    Klass("elegant-script", "Elegant Script", "B", all_tags=("/Script/Formal", "/Expressive/Sophisticated"), min=50),
    Klass("wedding", "Wedding Fonts", "B", tags=("/Seasonal/Valentine's Day",), min=85, also=("elegant-script",)),
    Klass("flourished", "Flourished Fonts", "B", names=("swash", "flourish", "flourished"), all_tags=("/Script/Formal", "/Expressive/Fancy"), min=50),
    Klass("swash", "Swash Fonts", "B", names=("swash", "swashes")),
    Klass("romantic", "Romantic Fonts", "B", tags=("/Seasonal/Valentine's Day",), min=80, also=("elegant-script",)),
    Klass("whimsical", "Whimsical Fonts", "B", tags=("/Theme/Wacky",)),
    Klass("fantasy", "Fantasy Fonts", "B", tags=("/Theme/Medieval",), all_tags=("/Expressive/Fancy", "/Expressive/Artistic"), min=50),
    Klass("magical", "Magical Fonts", "B", all_tags=("/Expressive/Fancy", "/Expressive/Excited"), min=50, also=("fantasy",)),
    Klass("fairy-tale", "Fairy Tale Fonts", "B", all_tags=("/Expressive/Fancy", "/Expressive/Childlike"), min=40),
    # C. Display and expressive
    Klass("display", "Display Fonts", "C", cats=("DISPLAY",)),
    Klass("headline", "Headline Fonts", "C", all_tags=("/Expressive/Loud", "/Expressive/Competent"), min=50),
    Klass("poster", "Poster Fonts", "C", tags=("/Expressive/Loud",), min=80),
    Klass("bold-display", "Bold Display Fonts", "C", all_tags=("/Expressive/Loud",), min=80, cats=()),
    Klass("experimental", "Experimental Fonts", "C", tags=("/Expressive/Innovative",), min=60),
    Klass("abstract", "Abstract Fonts", "C", all_tags=("/Expressive/Innovative", "/Expressive/Awkward"), min=60),
    Klass("artistic", "Artistic Fonts", "C", tags=("/Expressive/Artistic",), min=50),
    Klass("psychedelic", "Psychedelic Fonts", "C", tags=("/Theme/Blobby",), all_tags=("/Expressive/Excited", "/Expressive/Wacky"), min=50),
    Klass("optical-illusion", "Optical Illusion Fonts", "C", tags=("/Theme/Shaded", "/Theme/Inline"), names=("illusion", "3d", "shade", "shadow")),
    Klass("unconventional", "Unconventional Typography", "C", tags=("/Expressive/Awkward",), min=85),
    Klass("variable-display", "Variable Display Fonts", "C", cats=("DISPLAY",), axes=("any",), both=True),
    # D. Vintage and historical
    Klass("vintage", "Vintage Fonts", "D", tags=("/Expressive/Vintage",), min=75),
    Klass("retro", "Retro Fonts", "D", tags=("/Expressive/Vintage",), min=88),
    Klass("1970s", "1970s Fonts", "D", all_tags=("/Expressive/Vintage", "/Theme/Blobby")),
    Klass("1980s", "1980s Fonts", "D", all_tags=("/Expressive/Vintage", "/Theme/Techno")),
    Klass("1990s", "1990s Fonts", "D", all_tags=("/Expressive/Vintage", "/Theme/Pixel")),
    Klass("y2k", "Y2K Fonts", "D", all_tags=("/Expressive/Futuristic", "/Expressive/Playful"), min=50),
    Klass("art-deco", "Art Deco", "D", tags=("/Theme/Art Deco",)),
    Klass("art-nouveau", "Art Nouveau", "D", tags=("/Theme/Art Nouveau",)),
    Klass("victorian", "Victorian Fonts", "D", tags=("/Theme/Tuscan", "/Serif/Fat Face"), all_tags=("/Expressive/Vintage", "/Expressive/Fancy"), min=50),
    Klass("edwardian", "Edwardian Fonts", "D", all_tags=("/Script/Formal", "/Expressive/Vintage"), min=40),
    Klass("medieval", "Medieval Fonts", "D", tags=("/Theme/Medieval",)),
    Klass("western", "Western Fonts", "D", tags=("/Theme/Tuscan", "/Theme/Woodtype"), min=60),
    Klass("old-english", "Old English Fonts", "D", tags=("/Theme/Blackletter",), names=("english",)),
    Klass("renaissance", "Renaissance Fonts", "D", tags=("/Serif/Humanist Venetian", "/Serif/Old Style Garalde")),
    Klass("classical", "Classical Fonts", "D", tags=("/Serif/Old Style Garalde", "/Serif/Didone"), all_tags=("/Expressive/Sophisticated", "/Expressive/Calm"), min=60),
    Klass("typewriter", "Typewriter Fonts", "D", names=("typewriter", "courier", "elite", "mono"), all_tags=("/Monospace/Monospace", "/Expressive/Vintage"), min=30),
    Klass("newspaper", "Newspaper Fonts", "D", tags=("/Serif/Transitional", "/Serif/Scotch"), all_tags=("/Purpose/Easy Reading",)),
    Klass("industrial", "Industrial Fonts", "D", tags=("/Theme/Stencil",), all_tags=("/Expressive/Rugged", "/Expressive/Stiff"), min=60),
    # E. Gothic and dramatic
    Klass("gothic", "Gothic Fonts", "E", tags=("/Theme/Blackletter",), names=("gothic",)),
    Klass("blackletter", "Blackletter", "E", tags=("/Theme/Blackletter",)),
    Klass("fraktur", "Fraktur", "E", tags=("/Theme/Blackletter",), names=("fraktur",)),
    Klass("textura", "Textura", "E", tags=("/Theme/Blackletter",), names=("textura",)),
    Klass("medieval-script", "Medieval Script", "E", all_tags=("/Theme/Medieval", "/Script/Formal")),
    Klass("horror", "Horror Fonts", "E", tags=("/Seasonal/Halloween",), min=95),   # Google's Halloween tag is noisy below this
    Klass("dark-fantasy", "Dark Fantasy Fonts", "E", tags=("/Theme/Blackletter",), all_tags=("/Theme/Medieval",), min=40),
    Klass("metal", "Metal Fonts", "E", all_tags=("/Theme/Blackletter", "/Expressive/Rugged"), min=30),
    Klass("heavy-metal", "Heavy Metal Fonts", "E", all_tags=("/Theme/Blackletter", "/Expressive/Loud"), min=50),
    Klass("tattoo", "Tattoo Fonts", "E", tags=("/Theme/Blackletter",), all_tags=("/Script/Formal", "/Expressive/Rugged"), min=40),
    Klass("occult-decorative", "Occult-Inspired Decorative Fonts", "E", all_tags=("/Theme/Medieval", "/Expressive/Fancy"), min=40),
    # F. Modern, technological and futuristic
    Klass("futuristic", "Futuristic Fonts", "F", tags=("/Expressive/Futuristic",), min=50),
    Klass("sci-fi", "Sci-Fi Fonts", "F", tags=("/Expressive/Futuristic",), min=75),
    Klass("cyberpunk", "Cyberpunk Fonts", "F", all_tags=("/Expressive/Futuristic", "/Theme/Techno"), min=40),
    Klass("tech", "Tech Fonts", "F", tags=("/Theme/Techno",)),
    Klass("digital", "Digital Fonts", "F", tags=("/Theme/Pixel",), names=("digital", "lcd", "segment")),
    Klass("computer", "Computer Fonts", "F", tags=("/Theme/Pixel", "/Monospace/Monospace"), names=("code", "computer", "terminal")),
    Klass("matrix", "Matrix-Inspired Fonts", "F", all_tags=("/Monospace/Monospace", "/Expressive/Futuristic"), min=30),
    Klass("space", "Space Fonts", "F", names=("space", "orbit", "orbitron", "galaxy", "astro", "cosmic", "nasa"), also=("sci-fi",)),
    Klass("robotic", "Robotic Fonts", "F", all_tags=("/Theme/Techno", "/Expressive/Stiff"), min=30),
    Klass("mechanical", "Mechanical Fonts", "F", tags=("/Theme/Stencil",), all_tags=("/Theme/Techno",)),
    Klass("minimalist", "Minimalist Fonts", "F", all_tags=("/Expressive/Calm", "/Expressive/Competent"), min=70, cats=()),
    Klass("architectural", "Architectural Fonts", "F", all_tags=("/Expressive/Stiff", "/Expressive/Competent"), min=70),
    Klass("geometric-experimental", "Geometric Experimental Fonts", "F", all_tags=("/Sans/Geometric", "/Expressive/Innovative"), min=40),
    Klass("holographic", "Holographic-Style Fonts", "F", E),
    Klass("cyber", "Cyber Fonts", "F", tags=("/Theme/Techno",), also=("cyberpunk",)),
    # G. Playful and entertainment
    Klass("cartoon", "Cartoon Fonts", "G", tags=("/Expressive/Childlike", "/Theme/Wacky"), min=70),
    Klass("comic", "Comic Fonts", "G", all_tags=("/Expressive/Playful", "/Expressive/Childlike"), min=60, names=("comic",)),
    Klass("bubble", "Bubble Fonts", "G", tags=("/Theme/Blobby",), names=("bubble", "bubblegum")),
    Klass("balloon", "Balloon Fonts", "G", tags=("/Theme/Blobby",), names=("balloon",)),
    Klass("playful", "Playful Fonts", "G", tags=("/Expressive/Playful",), min=70),
    Klass("kids", "Kids Fonts", "G", tags=("/Expressive/Childlike",), min=60),
    Klass("childrens-book", "Children's Book Fonts", "G", tags=("/Purpose/Learn To Write",), all_tags=("/Expressive/Childlike", "/Expressive/Sincere"), min=40),
    Klass("comic-book", "Comic Book Fonts", "G", names=("comic", "bangers", "comics"), all_tags=("/Expressive/Loud", "/Expressive/Playful"), min=60, exclude=("/Theme/Pixel", "/Theme/Techno", "/Expressive/Business")),
    Klass("animated-typography", "Animated Typography Fonts", "G", E),
    Klass("gaming", "Gaming Fonts", "G", tags=("/Theme/Pixel",), all_tags=("/Expressive/Futuristic", "/Expressive/Loud"), min=50),
    Klass("esports", "Esports Fonts", "G", all_tags=("/Expressive/Futuristic", "/Expressive/Active"), min=50),
    Klass("pixel", "Pixel Fonts", "G", tags=("/Theme/Pixel",)),
    Klass("arcade", "Arcade Fonts", "G", tags=("/Theme/Pixel",), names=("arcade", "press start", "8bit", "bit")),
    Klass("video-game", "Video Game Fonts", "G", tags=("/Theme/Pixel",), also=("gaming",)),
    # H. Street and urban
    Klass("graffiti", "Graffiti Fonts", "H", names=("graffiti", "tag", "spray", "street"), all_tags=("/Theme/Brush", "/Expressive/Loud", "/Expressive/Rugged"), min=50),
    Klass("street-art", "Street Art Fonts", "H", all_tags=("/Theme/Brush", "/Expressive/Rugged"), min=40),
    Klass("tagging", "Tagging Fonts", "H", names=("tag", "tagger", "calligraffitti", "rock salt", "permanent marker", "knewave", "sedgwick ave")),
    Klass("urban", "Urban Fonts", "H", all_tags=("/Expressive/Rugged", "/Expressive/Loud"), min=60),
    Klass("marker", "Marker Fonts", "H", names=("marker", "sharpie", "felt"), all_tags=("/Script/Handwritten", "/Expressive/Loud"), min=50),
    Klass("spray-paint", "Spray-Paint-Style Fonts", "H", names=("spray", "paint", "drip")),
    Klass("skateboard", "Skateboard Fonts", "H", all_tags=("/Theme/Distressed", "/Expressive/Active"), min=30),
    Klass("hip-hop", "Hip-Hop Fonts", "H", all_tags=("/Expressive/Loud", "/Expressive/Rugged", "/Expressive/Excited"), min=50),
    Klass("underground", "Underground Fonts", "H", all_tags=("/Theme/Distressed", "/Expressive/Rugged"), min=40),
    # I. Three-dimensional and special effects (mostly treatments: built as effects and presets)
    Klass("3d", "3D Fonts", "I", E, tags=("/Theme/Shaded",), names=("3d",)),
    Klass("extruded", "Extruded Fonts", "I", E, tags=("/Theme/Shaded",)),
    Klass("shadow", "Shadow Fonts", "I", E, tags=("/Theme/Shaded",), names=("shadow", "shadows")),
    Klass("outline", "Outline Fonts", "I", E, names=("outline", "outlined", "hollow")),
    Klass("inline", "Inline Fonts", "I", E, tags=("/Theme/Inline",), names=("inline",)),
    Klass("double-line", "Double-Line Fonts", "I", E, tags=("/Theme/Inline",), names=("double", "multiline")),
    Klass("stencil", "Stencil Fonts", "I", tags=("/Theme/Stencil",), names=("stencil",)),
    Klass("cut-out", "Cut-Out Fonts", "I", E, tags=("/Theme/Stencil",)),
    Klass("layered", "Layered Fonts", "I", E, names=("layer", "layered")),
    Klass("distressed", "Distressed Fonts", "I", tags=("/Theme/Distressed",)),
    Klass("grunge", "Grunge Fonts", "I", all_tags=("/Theme/Distressed", "/Expressive/Rugged"), min=40),
    Klass("textured", "Textured Fonts", "I", E, tags=("/Theme/Distressed",)),
    Klass("rough", "Rough Fonts", "I", tags=("/Theme/Distressed",), all_tags=("/Expressive/Rugged", "/Expressive/Awkward"), min=80),
    Klass("broken", "Broken Fonts", "I", names=("broken", "crack", "cracked", "shatter")),
    Klass("glitch", "Glitch Fonts", "I", E, names=("glitch",)),
    Klass("neon", "Neon-Style Fonts", "I", E, names=("neon", "tubes")),
    Klass("chrome", "Chrome-Style Fonts", "I", E),
    Klass("metallic", "Metallic-Style Fonts", "I", E),
    Klass("engraved", "Engraved-Style Fonts", "I", E, names=("engraved", "engrave")),
    Klass("embossed", "Embossed-Style Fonts", "I", E),
    Klass("letterpress", "Letterpress-Style Fonts", "I", E, tags=("/Theme/Woodtype",)),
    # J. Natural and organic
    Klass("organic", "Organic Fonts", "J", all_tags=("/Expressive/Calm", "/Expressive/Sincere", "/Script/Handwritten"), min=30),
    Klass("botanical", "Botanical Fonts", "J", names=("botanical", "leaf", "flora", "garden"), all_tags=("/Script/Formal", "/Expressive/Calm"), min=40),
    Klass("floral", "Floral Fonts", "J", names=("floral", "flower", "rose", "blossom", "lily")),
    Klass("nature", "Nature-Inspired Fonts", "J", also=("organic", "botanical", "floral")),
    Klass("earthy", "Earthy Fonts", "J", all_tags=("/Expressive/Rugged", "/Expressive/Calm", "/Expressive/Sincere"), min=55),
    Klass("rustic", "Rustic Fonts", "J", tags=("/Theme/Woodtype",), all_tags=("/Expressive/Rugged", "/Expressive/Vintage"), min=75),
    Klass("chalk", "Chalk Fonts", "J", names=("chalk", "chalkboard", "chalky", "fredericka the great", "cabin sketch", "schoolbell", "londrina sketch", "covered by your grace")),
    Klass("pencil", "Pencil Fonts", "J", names=("pencil", "sketch", "sketched", "crayon")),
    Klass("watercolor", "Watercolor Lettering", "J", E, names=("watercolor", "watercolour")),
    Klass("hand-painted", "Hand-Painted Fonts", "J", tags=("/Theme/Brush",), names=("painted", "paint", "brush")),
    Klass("calligraphic-brush", "Calligraphic Brush Fonts", "J", all_tags=("/Theme/Brush", "/Script/Formal")),
    # K. Cultural and multilingual (from each family's language subsets)
    Klass("japanese", "Japanese Typography", "K", subsets=("japanese",)),
    Klass("chinese", "Chinese Typography", "K", subsets=("chinese-simplified", "chinese-traditional", "chinese-hongkong")),
    Klass("korean", "Korean Typography", "K", subsets=("korean",)),
    Klass("arabic", "Arabic Typography", "K", subsets=("arabic",)),
    Klass("hebrew", "Hebrew Typography", "K", subsets=("hebrew",)),
    Klass("hindi", "Hindi Typography", "K", subsets=("devanagari",)),
    Klass("devanagari", "Devanagari Typography", "K", subsets=("devanagari",)),
    Klass("bengali", "Bengali Typography", "K", subsets=("bengali",)),
    Klass("cyrillic", "Cyrillic Typography", "K", subsets=("cyrillic", "cyrillic-ext")),
    Klass("greek", "Greek Typography", "K", subsets=("greek", "greek-ext")),
    Klass("thai", "Thai Typography", "K", subsets=("thai",)),
    Klass("vietnamese", "Vietnamese Typography", "K", subsets=("vietnamese",)),
    Klass("african", "African-language Typography", "K", subsets=("ethiopic", "nko", "tifinagh", "vai", "adlam", "bamum", "osmanya")),
    Klass("latin-extended", "Latin Extended Typography", "K", subsets=("latin-ext",)),
    Klass("multilingual", "Multilingual Typography", "K", subsets=("*4",)),   # four or more writing systems
)

BY_KEY = {k.key: k for k in CLASSES}
LATIN_FAMILY = {"latin", "latin-ext", "vietnamese", "menu"}   # one writing system for the "multilingual" count


def _has(tags: dict[str, int], tag: str, minimum: int) -> bool:
    return tags.get(tag, 0) >= minimum


def _name_words(name: str) -> set[str]:
    return {w for w in name.lower().replace("-", " ").split()}


def _axes_match(rule: str, axes: dict[str, tuple[float, float]]) -> bool:
    if rule == "any":
        return bool(axes)
    tag, op, val = rule[:4], rule[4], float(rule[5:])
    lo, hi = axes.get(tag, (None, None))
    if lo is None:
        return False
    return lo < val if op == "<" else hi > val


def _direct(k: Klass, *, category: str, tags: dict[str, int], subsets: set[str], name: str, axes: dict) -> bool:
    if k.exclude and any(_has(tags, t, 50) for t in k.exclude):
        return False
    if k.both:
        return category in k.cats and any(_axes_match(r, axes) for r in k.axes)
    if k.cats and category in k.cats:
        return True
    if k.tags and any(_has(tags, t, k.min) for t in k.tags):
        return True
    if k.all_tags and all(_has(tags, t, k.min) for t in k.all_tags):
        return True
    if k.subsets:
        if k.subsets == ("*4",):
            scripts = {s for s in subsets if s not in LATIN_FAMILY} | ({"latin"} if subsets & LATIN_FAMILY else set())
            scripts -= {"menu"}
            if len(scripts) >= 4:
                return True
        elif subsets & set(k.subsets):
            return True
    if k.names:
        words, low = _name_words(name), name.lower()
        if any((n in words) if " " not in n else (n in low) for n in k.names):
            return True
    if k.axes and any(_axes_match(r, axes) for r in k.axes):
        return True
    return False


def classify(*, category: str, tags: dict[str, int], subsets: list[str] | set[str], name: str,
             axes: dict[str, tuple[float, float]] | None = None) -> list[str]:
    """Every class key this family belongs to, in taxonomy order."""
    subsets, axes = set(subsets), axes or {}
    hit = {k.key for k in CLASSES if _direct(k, category=category, tags=tags, subsets=subsets, name=name, axes=axes)}
    for _ in range(2):   # umbrella classes take in their members' fonts
        hit |= {k.key for k in CLASSES if k.also and any(a in hit for a in k.also)}
    return [k.key for k in CLASSES if k.key in hit]


def taxonomy() -> list[dict]:
    return [{"key": k.key, "label": k.label, "group": k.group, "group_label": GROUPS[k.group], "kind": k.kind} for k in CLASSES]

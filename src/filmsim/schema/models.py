"""Resolved (complete, fully validated) preset models.

Files on disk are *partial* (see ``partial.py``); the resolver merges an
inheritance chain into a plain dict which is then validated against these
models.  The renderer only ever sees instances of these classes.

Units follow brief §4.2: nm, µm, grains/µm², log10 density, log10 H (lux·s),
cycles/mm.  Field order here is the key order used when saving.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from .fields import F

SCHEMA_VERSION = 1
ID_PATTERN = r"^[a-z0-9]+(?:[-_][a-z0-9]+)*$"
PRESET_ID_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"


class Base(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, allow_inf_nan=False)


def _notes() -> Any:
    return F("", desc="Notes")


# --------------------------------------------------------------------------
# Spectral curves (§4.3)
# --------------------------------------------------------------------------


class Band(Base):
    peak_nm: float = F(..., unit="nm", ge=380, le=780, soft=(380, 780), step=1,
                       desc="Band centre wavelength, within the spectral grid (380–780 nm)")
    fwhm_nm: float = F(..., unit="nm", ge=5, le=400, soft=(10, 200), step=1,
                       desc="Full width at half maximum: at least the grid step (5 nm), at most the grid span (400 nm).")
    gain: float = F(1.0, ge=0, le=10, soft=(0, 2), step=0.01, desc="Peak height of this band")


class BandsCurve(Base):
    model: Literal["bands"] = "bands"
    bands: list[Band] = F([], desc="Sum of Gaussian bands")


class SampledCurve(Base):
    model: Literal["sampled"] = "sampled"
    start_nm: float = F(380, unit="nm", desc="Wavelength of the first sample")
    step_nm: float = F(5, unit="nm", gt=0, desc="Sample spacing.")
    values: list[float] = F([], desc="Linear values on the spectral grid")


class FileCurve(Base):
    model: Literal["file"] = "file"
    path: str = F(..., desc="CSV path, relative to the preset search root (e.g. curves/x.csv)")
    column: str = F("value", desc="CSV column holding the values; first column is wavelength_nm")


class EdgeCurve(Base):
    model: Literal["edge"] = "edge"
    cut_nm: float = F(..., unit="nm", ge=380, le=780, soft=(380, 780), step=1,
                      desc="50% transmittance wavelength, within the spectral grid (380–780 nm)")
    slope_nm: float = F(10, unit="nm", ge=1, le=200, soft=(2, 80), step=1, desc="10–90% transition width")
    pass_: Literal["above", "below"] = F("above", alias="pass", desc="Which side of the edge passes light")


class NeutralCurve(Base):
    model: Literal["neutral"] = "neutral"
    value: float = F(1.0, ge=0, le=10, soft=(0, 2), step=0.01, desc="Flat spectral value")


SpectralCurve = Annotated[
    BandsCurve | SampledCurve | FileCurve | EdgeCurve | NeutralCurve,
    Field(discriminator="model"),
]


LensFilter = Literal["none", "12", "25", "89B", "87", "87C"]


class Sensitivity(Base):
    native_blue: float = F(
        1.0, ge=0, le=1, soft=(0, 1), step=0.01,
        desc="Scale of the intrinsic silver-halide blue/UV response",
    )
    sensitised: SpectralCurve = F(default_factory=BandsCurve, desc="Dye-sensitised response.")
    infrared: SampledCurve | None = F(None, desc="Infrared films: sensitivity beyond the spectral grid (from 785 nm), on the same scale")


# --------------------------------------------------------------------------
# Stock (§4.4)
# --------------------------------------------------------------------------


class Population(Base):
    id: str = F(..., pattern=ID_PATTERN, desc="Population id, unique within the layer")
    mean_diameter_um: float = F(
        ..., unit="µm", ge=0.01, le=10, soft=(0.05, 3), step=0.01,
        desc="Mean projected grain diameter (log-normal distribution)",
    )
    log_sigma: float = F(
        0.3, ge=0, le=1.5, soft=(0, 1), step=0.01,
        desc="Log-normal spread of diameters. Narrow = high contrast, wide = long latitude",
    )
    per_um2: float = F(
        ..., unit="grains/µm²", gt=0, le=1000, soft=(0.1, 100), step=0.1,
        desc="Grain density per µm² of film area",
    )
    quantum_efficiency: float = F(
        0.4, ge=0, le=1, soft=(0, 0.5), step=0.001,
        desc="Fraction of incident photons that produce a latent-image hit",
    )
    hits_to_develop: int = F(
        4, ge=0, le=50, soft=(1, 12), step=1,
        desc="Photon hits needed for a grain to become developable",
    )
    aspect_ratio: float | None = F(
        None, ge=1, le=100, soft=(1, 20), step=0.5,
        desc="Grain diameter / thickness for this population: 1 = cubic, above 1 = tabular, blank = the layer's shape",
    )
    dye_limit: float = F(
        0.0, ge=0, le=50, soft=(0, 5), step=0.1,
        desc="How far the dye couplers around these grains run out, makes grain finer in dense parts, 0 = never, colour films only",
    )
    sensitivity: Sensitivity | None = F(
        None,
        desc="Spectral sensitivity of this population. Blank = use the layer's pre-existing sensitivity",
    )


class Clumping(Base):
    """Grains gathered into clumps (a Matérn cluster process).

    A fraction of the layer's grains sits in clumps: discs of ``radius_um``
    around random centres, ``grains_per_clump`` grains each (all populations,
    in proportion to their densities).  The rest are spread at random.  Noise
    spectra of B&W films leave room for clumps of about 1–1.5 µm, not larger.
    """

    radius_um: float = F(
        1.25, unit="µm", ge=0.5, le=100, soft=(0.5, 10), step=0.1,
        desc="Radius of a hard edged clump",
    )
    grains_per_clump: float = F(
        45, ge=1, le=100000, soft=(5, 2000), step=5,
        desc="Average number of grains per clump",
    )
    fraction: float = F(
        0.3, ge=0, le=1, soft=(0, 1), step=0.01,
        desc="Fraction of the grains that sit in clumps; the rest are spread at random",
    )


class Grain(Base):
    shape: Literal["cubic", "tabular"] = F(
        "cubic", desc="Tabular grains are less dense, but are faster, with finer grain",
    )
    aspect_ratio: float | None = F(
        None, ge=1, le=100, soft=(1, 20), step=0.5,
        desc="Diameter / thickness of tabular grains (default 8)",
    )
    fog_probability: float = F(
        0.002, ge=0, le=1, soft=(0, 0.05), step=0.001,
        desc="Probability that an unexposed grain develops",
    )
    populations: list[Population] = F([], desc="Grain size populations (e.g. fast/slow)")
    clumping: Clumping | None = F(None, desc="Optional grain clumping (texturing at the clump scale)")


class EmergentResponse(Base):
    mode: Literal["emergent"] = "emergent"


class TargetResponse(Base):
    mode: Literal["target"] = "target"
    points: list[tuple[float, float]] = F(
        [], desc="Target characteristic curve as [log10 H, density] pairs, increasing in log H"
    )
    light: Literal["daylight", "balanced"] = F(
        "daylight", desc="Light of these exposures: daylight without a lens filter, as in all curves made before 2027, "
        "or the light the film is balanced for, through its lens filter"
    )


Response = Annotated[EmergentResponse | TargetResponse, Field(discriminator="mode")]


class MaskingCoupler(Base):
    spectral_density: SpectralCurve = F(
        default_factory=BandsCurve, desc="Spectral density of the unreacted coupler"
    )
    density: float = F(
        0.3, ge=0, le=3, soft=(0, 1), step=0.01, desc="Peak density of the mask",
    )


class Dye(Base):
    forms: Literal["yellow", "magenta", "cyan", "silver", "custom"] = F(
        ..., desc="What this layer forms on development"
    )
    spectral_density: SpectralCurve = F(
        default_factory=BandsCurve, desc="Spectral density of the dye, peak near 1, not used by silver layers"
    )
    max_density: float = F(2.4, unit="D", ge=0, le=6, soft=(0, 4), step=0.05, desc="Maximum density.")
    grain_transmittance: float = F(
        0.0, ge=0, le=0.95, soft=(0, 0.9), step=0.01,
        desc="Light that passes through one developed grain: 0 = opaque; applies to silver layers only",
    )
    cloud_radius_um: float = F(
        3.0, unit="µm", ge=0, le=100, soft=(0, 15), step=0.1,
        desc="Radius of the dye cloud around a grain, larger values are softer, does not apply to silver layers",
    )
    masking_coupler: MaskingCoupler | None = F(None, desc="Coloured masking coupler (orange mask)")


class DerivedMTF(Base):
    mode: Literal["derived"] = "derived"
    scatter_um: float | None = F(None, unit="µm", gt=0, le=200, soft=(4, 40), step=0.5, desc="Spread of light in this layer, higher is softer, blank = from the depth of the layer")


class SampledMTF(Base):
    mode: Literal["sampled"] = "sampled"
    points: list[tuple[float, float]] = F(
        [], desc="[cycles/mm, response] pairs, increasing in frequency"
    )


MTF = Annotated[DerivedMTF | SampledMTF, Field(discriminator="mode")]


class EmulsionLayer(Base):
    id: str = F(..., pattern=ID_PATTERN, desc="Layer id, must be unique within the film stock")
    role: Literal["emulsion"] = "emulsion"
    label: str = F("", desc="Display label.")
    thickness_um: float = F(5.0, unit="µm", ge=0, le=100, soft=(0, 25), step=0.1, desc="Layer thickness, deeper and thicker layers are softer when MTF is derived")
    sensitivity: Sensitivity = F(default_factory=Sensitivity)
    absorptance: float = F(0.4, ge=0, le=0.95, soft=(0, 0.9), step=0.01, desc="Share of light absorbed by this layer, used with the accurate light path")
    grain: Grain = F(default_factory=Grain)
    response: Response = F(default_factory=EmergentResponse)
    dye: Dye
    mtf: MTF = F(default_factory=DerivedMTF)


class FilterLayer(Base):
    id: str = F(..., pattern=ID_PATTERN, desc="Layer id, must be unique within the film stock")
    role: Literal["filter"] = "filter"
    label: str = F("", desc="Display label.")
    thickness_um: float = F(1.0, unit="µm", ge=0, le=100, soft=(0, 10), step=0.1, desc="Layer thickness")
    transmittance: SpectralCurve = F(default_factory=lambda: NeutralCurve(value=1.0))
    removed_in_processing: bool = F(True, desc="The filter dye is washed out in processing")


class InterlayerLayer(Base):
    id: str = F(..., pattern=ID_PATTERN, desc="Layer id, must be unique within the film stock")
    role: Literal["interlayer"] = "interlayer"
    label: str = F("", desc="Display label.")
    thickness_um: float = F(1.0, unit="µm", ge=0, le=100, soft=(0, 10), step=0.1, desc="Layer thickness")


Layer = Annotated[EmulsionLayer | FilterLayer | InterlayerLayer, Field(discriminator="role")]


class Antihalation(Base):
    type: Literal["none", "dyed_base", "remjet"] = F("dyed_base", desc="Antihalation method.")
    strength: float = F(0.6, ge=0, le=1, soft=(0, 1), step=0.01, desc="Fraction of back-reflected light absorbed preventing halations")


class DerivedHalation(Base):
    mode: Literal["derived"] = "derived"
    back_reflectance: float = F(0.04, ge=0, le=1, soft=(0, 0.2), step=0.005, desc="Reflectance at the back of the base")


class ExplicitHalation(Base):
    mode: Literal["explicit"] = "explicit"
    strength: float = F(0.05, ge=0, le=1, soft=(0, 0.5), step=0.005, desc="Reflected light as a fraction of the direct exposure")
    spread_um: float = F(200, unit="µm", ge=0, le=5000, soft=(0, 1000), step=5, desc="Halation spread")


Halation = Annotated[DerivedHalation | ExplicitHalation, Field(discriminator="mode")]


class FilmBase(Base):
    material: str = F("triacetate", desc="Base material.")
    thickness_um: float = F(125, unit="µm", ge=0, le=1000, soft=(0, 300), step=1, desc="Base thickness, sets the size of the halation")
    base_density: float = F(0.05, unit="D", ge=0, le=3, soft=(0, 0.5), step=0.01, desc="Optical density of the film's clear base")
    antihalation: Antihalation = F(default_factory=Antihalation)
    halation: Halation = F(default_factory=DerivedHalation)


class Optics(Base):
    """Switches for light spread inside the film.  They are part of the stock,
    so applying a stock preset sets them."""

    halation: bool = F(False, desc="Light reflected from the back of the base glows around bright areas")
    mtf: bool = F(False, desc="Light scatter in the emulsion softens the image")
    light_path: bool = F(False, desc="Each layer absorbs received light, each layer below receives less, off = only filters absorb light")
    through_base: bool = F(False, desc="Film is exposed from the reverse side, but requires the accurate light path")


class DirCoupler(Base):
    from_: str = F(..., alias="from", desc="Layer whose development releases the inhibitor")
    to: str = F(..., desc="Layer whose development is inhibited")
    strength: float = F(0.1, ge=0, le=5, soft=(0, 1), step=0.01, desc="Inhibition strength.")
    spread_um: float = F(10, unit="µm", ge=0, le=500, soft=(0, 50), step=0.5, desc="Diffusion distance of the inhibitor")
    runs_out_at: float | None = F(None, gt=0, le=10, soft=(0.05, 1), step=0.01, desc="Share of developed grains at which the coupler is mostly used up, blank = never")


class Couplers(Base):
    dir: list[DirCoupler] = F([], desc="DIR coupler edges")


class ScreenElement(Base):
    id: str = F(..., pattern=ID_PATTERN, desc="Name of this colour, must be unique within the screen")
    share: float = F(1.0, gt=0, le=100, soft=(0, 100), step=1, desc="How many of the grains have this colour, compared with the others")
    transmittance: SpectralCurve = F(default_factory=lambda: NeutralCurve(value=1.0))


class ColourScreen(Base):
    """A mosaic of coloured grains on top of a B&W emulsion.  Light passes it when the picture is taken, and again when it is seen."""

    elements: list[ScreenElement] = F([], desc="The colours of the grains")
    grain_um: float = F(15.0, unit="µm", ge=1, le=500, soft=(5, 50), step=0.5, desc="Mean diameter of the coloured grains")
    grain_sigma: float = F(0.12, ge=0, le=0.4, soft=(0, 0.3), step=0.01, desc="How much the diameters differ, as a share of the mean")
    per_mm2: float = F(6200, unit="grains/mm²", ge=4, le=1000000, soft=(500, 50000), step=100, desc="Number of coloured grains, what they leave open is black")


class DyesProfile(Base):
    mode: Literal["dyes"] = "dyes"
    neutral: tuple[float, float, float] | None = F(None, desc="Slide film: Status A densities above clear film; only their proportions count, empty = equal densities look grey")


class MatrixProfile(Base):
    mode: Literal["matrix"] = "matrix"
    acts_on: Literal["density", "light"] = F("density", desc="What the matrix mixes, density = the film's densities, light = the picture's light after the scan, as in a digital camera")
    r: tuple[float, float, float] = F((1.0, 0.0, 0.0), desc="Red output")
    g: tuple[float, float, float] = F((0.0, 1.0, 0.0), desc="Green output")
    b: tuple[float, float, float] = F((0.0, 0.0, 1.0), desc="Blue output")


class PlateProfile(Base):
    """Silver on a dark plate, seen by reflected light (daguerreotype, tintype, ambrotype)."""

    mode: Literal["plate"] = "plate"
    image: tuple[float, float, float] = F((0.8, 0.77, 0.72), desc="Colour of an area fully covered by silver, as linear R, G and B")
    backing: tuple[float, float, float] = F((0.02, 0.02, 0.02), desc="Colour of the bare plate, as linear R, G and B")


ScanProfile = Annotated[DyesProfile | MatrixProfile | PlateProfile, Field(discriminator="mode")]


class DevelopmentCurve(Base):
    minutes: float = F(..., unit="min", gt=0, le=1000, desc="Development time of this curve")
    points: list[tuple[float, float]] = F(
        ..., desc="Characteristic curve as [log10 H in lux·s, density above the base] pairs, increasing in log H",
    )


class PublishedDevelopment(Base):
    """Characteristic curves measured for this film in one developer, at one or more times."""

    developer: str = F(..., desc="Developer and dilution, e.g. D-76 or D-76 1:1, this must match the name in the development preset")
    conditions: str = F("", desc="Temperature, tank and so on")
    source: str = F("", desc="Where the curves come from")
    normal_minutes: float = F(..., unit="min", gt=0, le=1000, desc="The development time that time = 1 stands for")
    curves: list[DevelopmentCurve] = F([], desc="One curve per development time")


class Reciprocity(Base):
    points: list[tuple[float, float]] = F([], desc="Speed lost in long and very short exposures, as [seconds, stops] pairs")
    layers: dict[str, list[tuple[float, float]]] = F({}, desc="The same for single layers that lose more or less, by layer id")


class Envelope(Base):
    schema_version: int = F(SCHEMA_VERSION, ge=1, desc="File format version")
    id: str = F(..., pattern=PRESET_ID_PATTERN, desc="Unique kebab-case id (like-this-example-here)")
    name: str = F("", desc="Display name.")
    notes: str = _notes()
    inherits: str | None = F(None, desc="Parent preset id of the same type")


# Common camera formats: image area (long × short edge, mm)
FILM_FORMATS: dict[str, tuple[float, float]] = {
    "135": (36, 24),
    "135 half frame": (24, 18),
    "135 XPan": (65, 24),
    "APS-H": (30.2, 16.7),  # APS film, not the digital sensors of the same names
    "APS-C": (25.1, 16.7),
    "APS-P": (30.2, 9.5),
    "110": (17, 13),
    "126": (28, 28),
    "127 4×4": (40, 40),
    "120 6×4.5": (56, 41.5),
    "120 6×6": (56, 56),
    "120 6×7": (69.5, 56),
    "120 6×8": (76, 56),
    "120 6×9": (84, 56),
    "120 6×12": (112, 56),
    "120 6×17": (168, 56),
    "4×5 sheet": (121, 97),
    "5×7 sheet": (171, 120),
    "8×10 sheet": (244, 194),
    "Super 8 cine": (6.2, 4.2),
    "16 mm cine": (10.3, 7.5),
    "Super 16 cine": (12.5, 7.4),
    "35 mm cine, Academy": (22, 16),
    "35 mm cine, Super 35": (24.9, 18.7),
    "35 mm cine, VistaVision": (37.7, 25),
    "65 mm cine": (52.5, 23),
    "65 mm cine, IMAX": (70.4, 52.6),
    "Polaroid 600": (79, 79),
    "Polaroid pack": (95, 73),
    "Polaroid 4×5": (114, 90),
    "Instax Mini": (62, 46),
    "Instax Square": (62, 62),
    "Instax Wide": (99, 62),
    "Sixteenth plate": (41, 35),
    "Ninth plate": (64, 51),
    "Sixth plate": (83, 70),
    "Bon-ton plate": (89, 60),
    "Carte-de-visite plate": (89, 64),
    "Quarter plate": (108, 83),
    "Half plate": (140, 108),
    "Whole plate": (216, 165),
    "9×12 cm plate": (120, 90),
    "13×18 cm plate": (180, 130),
}
FilmFormatName = Literal[tuple(FILM_FORMATS)]  # type: ignore[valid-type]


class Stock(Base):
    schema_version: int = F(SCHEMA_VERSION, ge=1)
    type: Literal["stock"] = "stock"
    id: str = F(..., pattern=PRESET_ID_PATTERN)
    name: str = F("")
    group: str = F("", desc="Heading in the preset list")
    notes: str = _notes()
    inherits: str | None = F(None)
    kind: Literal["film", "paper"] = F("film", desc="Film or print paper")
    process_type: Literal[
        "colour_negative", "colour_reversal", "bw_negative", "bw_reversal", "colour_paper", "bw_paper", "passthrough"
    ] = F("colour_negative", desc="Type of film or paper, passthrough = no film simulation")
    developers: list[str] = F([], desc="Development presets for this stock, the preferred one first. Shown in the preset list")
    tags: list[str] = F([], desc="Tags for the filter in the film list, e.g. Portraits or Moody")
    film_format: FilmFormatName | None = F(None, desc="Film format of this stock, or its most usual one, set when the stock is chosen, blank = any")
    box_iso: float = F(400, ge=0.001, le=100000, soft=(6, 3200), step=1, desc="Nominal speed in box ISO")
    balance: Literal["daylight", "tungsten"] = F("daylight", desc="Light for which the film is balanced. tungsten: 3200 K, daylight turns blue")
    lens_filter: LensFilter = F("none", desc="Filter this film is meant to be used with, box ISO already includes its loss of light")
    daylight_filter_ev: tuple[float, float] | None = F(None, unit="EV", desc="Tungsten film: red and blue of the orange filter that makes a grey in daylight neutral, used by Daylight on tungsten film under White balance")
    base: FilmBase = F(default_factory=FilmBase)
    optics: Optics = F(default_factory=Optics)
    layers: list[Layer] = F([], desc="The layer stack index, where zero is the topmost layer where light enters the film stock first")
    couplers: Couplers = F(default_factory=Couplers)
    screen: ColourScreen | None = F(None, desc="Mosaic of coloured grains in front of a B&W emulsion (Autochrome), none = no mosaic")
    scan_profile: ScanProfile | None = F(
        None, desc="Colour profile for scanning, dyes = from the film's own dyes, matrix = custom, plate = silver image on a dark plate, none = no profile")
    reciprocity: Reciprocity = F(default_factory=Reciprocity, desc="Speed lost in long and very short exposures")
    published_development: list[PublishedDevelopment] = F(
        [], desc="Development curves from the datasheet, used when Match published curves is on")


# --------------------------------------------------------------------------
# Development (§4.5)
# --------------------------------------------------------------------------


class Developer(Base):
    name: str = F("", desc="Developer and dilution, e.g. D-76 or D-76 1:1, used to find the published curves")
    exhaustion: float = F(0.2, ge=0, le=1, soft=(0, 1), step=0.01, desc="Local developer exhaustion, creates adjacency effects")
    exhaustion_spread_um: float = F(40, unit="µm", ge=0, soft=(0, 200), step=1, desc="Spread of exhaustion")
    solvent_action: float = F(0.0, ge=0, le=1, soft=(0, 1), step=0.01, desc="Silver-halide solvent action, creates finer grain")


class LayerOverride(Base):
    contrast_scale: float | None = F(None, gt=0, le=10, soft=(0.5, 2), step=0.01, desc="Per-layer contrast multiplier, bias towards more silver or dye per developed grain")
    fog_scale: float | None = F(None, ge=0, le=50, soft=(0, 4), step=0.05, desc="Per-layer fog multiplier")
    time_scale: float | None = F(None, gt=0, le=10, soft=(0.5, 2), step=0.01, desc="Per-layer development time multiplier")


class Development(Base):
    schema_version: int = F(SCHEMA_VERSION, ge=1)
    type: Literal["development"] = "development"
    id: str = F(..., pattern=PRESET_ID_PATTERN)
    name: str = F("")
    group: str = F("", desc="Heading in the preset list")
    notes: str = _notes()
    inherits: str | None = F(None)
    process: str = F("C-41", desc="Free process label, C-41, E-6, ECN-2, RA-4, B&W")
    match_published: bool = F(False, desc="Development time follows the published curves for this film and developer, if there are any")
    push_pull_stops: float = F(0, unit="stops", ge=-6, le=6, soft=(-3, 3), step=0.5, desc="Push (+) or pull (−) processing")
    time_scale: float = F(1.0, gt=0, le=10, soft=(0.5, 2), step=0.01, desc="Development time multiplier")
    contrast_scale: float = F(1.0, gt=0, le=10, soft=(0.5, 2), step=0.01, desc="Contrast, higher values can also make the grain coarser")
    fog_scale: float = F(1.0, ge=0, le=50, soft=(0, 4), step=0.05, desc="Fog multiplier.")
    dir_scale: float = F(1.0, ge=0, le=10, soft=(0, 3), step=0.05, desc="Multiplier on all DIR coupler strengths")
    developer: Developer = F(default_factory=Developer)
    reversal: bool = F(False, desc="Reversal processing (first developer + colour developer)")
    layer_overrides: dict[str, LayerOverride] = F({}, desc="Per-layer overrides keyed by stock layer id")


# --------------------------------------------------------------------------
# Output (§4.6)
# --------------------------------------------------------------------------

Colourspace = Literal["sRGB", "Display P3", "Adobe RGB", "Rec.2020", "ProPhoto RGB"]
Illuminant = Literal["A", "tungsten_3200K", "halogen", "D50", "D55", "D65"]


class MaskAuto(Base):
    mode: Literal["auto"] = "auto"


class MaskManual(Base):
    mode: Literal["manual"] = "manual"
    base_rgb: tuple[float, float, float] = F((0.8, 0.5, 0.3), desc="Scanned film-base RGB to neutralise")


MaskRemoval = Annotated[MaskAuto | MaskManual, Field(discriminator="mode")]


class ChannelLevels(Base):
    black: float = F(0.0, ge=-1, le=1, soft=(-0.2, 0.5), step=0.005, desc="Black point.")
    white: float = F(1.0, ge=0.01, le=4, soft=(0.5, 1.5), step=0.005, desc="White point.")
    gamma: float = F(1.0, ge=0.05, le=10, soft=(0.3, 3), step=0.01, desc="Gamma.")


class Channels(Base):
    r: ChannelLevels = F(default_factory=ChannelLevels)
    g: ChannelLevels = F(default_factory=ChannelLevels)
    b: ChannelLevels = F(default_factory=ChannelLevels)


class Sharpen(Base):
    amount: float = F(0.0, ge=0, le=10, soft=(0, 3), step=0.05, desc="Unsharp-mask amount.")
    radius_px: float = F(1.0, unit="px", ge=0.1, le=50, soft=(0.3, 5), step=0.1, desc="Unsharp-mask radius.")


class Scan(Base):
    invert: Literal["auto", "always", "never"] = F("auto", desc="Auto inverts negatives but not reversal stocks")
    mask_removal: MaskRemoval = F(default_factory=MaskAuto)
    auto_balance: bool = F(False, desc="Removes a colour cast by equalising the channels")
    hold_mid_grey: bool = F(False, desc="Keeps mid-grey equally bright when the film is pushed or developed differently")
    film_profile: bool = F(True, desc="Use the film's colour profile, if it has one")
    set_up_for: Literal["auto", "film", "c41"] = F("auto", desc="Contrast the scanner expects, film = this film's, c41 = an ordinary C-41 film's, auto = c41 for cross-processed slide film, otherwise film")
    channels: Channels = F(default_factory=Channels)
    blur_px: float = F(0.0, unit="px", ge=0, le=50, soft=(0, 5), step=0.1, desc="Scanner blur.")
    sharpen: Sharpen = F(default_factory=Sharpen)
    output_colourspace: Colourspace = F("sRGB", desc="Colour space of exported files, as the preview is always sRGB")


class CC(Base):
    c: float = F(0, unit="CC", ge=-400, le=400, soft=(-50, 50), step=1, desc="Cyan filter, more makes a print from a negative redder")
    m: float = F(0, unit="CC", ge=-400, le=400, soft=(-50, 50), step=1, desc="Magenta filter, more makes a print from a negative greener")
    y: float = F(0, unit="CC", ge=-400, le=400, soft=(-50, 50), step=1, desc="Yellow filter, more makes a print from a negative bluer")


class Enlarger(Base):
    illuminant: Illuminant = F("tungsten_3200K", desc="Enlarger lamp.")
    balance: Literal["auto", "manual"] = F("auto", desc="Affects colour papers only, auto = neutral filters plus any additional ones, manual = filters must be added manually")
    filtration_cc: CC = F(default_factory=CC)
    contrast_filter: Literal["none", "00", "0", "1", "2", "3", "4", "5"] = F("none", desc="Contrast filter for B&W paper, 00 is the softest, 5 the hardest")
    exposure_stops: float = F(0.0, unit="stops", ge=-10, le=10, soft=(-3, 3), step=0.1, desc="Print exposure, higher values make a print from a negative darker")
    diffusion: float = F(0.0, ge=0, le=1, soft=(0, 1), step=0.01, desc="A condenser gives silver negatives more contrast and grain, 0 = condenser, 1 = diffuser")
    print_long_edge_mm: float = F(254, unit="mm", ge=10, le=5000, soft=(100, 1000), step=1, desc="Long edge of the print")


class Viewing(Base):
    illuminant: Illuminant = F("D50", desc="Light in which the print is viewed")
    flare: float = F(0.0, ge=0, le=0.2, soft=(0, 0.1), step=0.001, desc="Room light reflected by the print, as a share of paper white, lifts black values. 0 is default, a real print has about 0.01")


class Print(Base):
    paper_stock: str = F(..., desc="Stock id of 'paper'")
    paper_development: str = F(..., desc="Development id for the paper")
    source: Literal["auto", "film", "scan"] = F("auto", desc="film = print from the film, scan = print from an inverted scan, auto = picks the usual one")
    enlarger: Enlarger = F(default_factory=Enlarger)
    viewing: Viewing = F(default_factory=Viewing)
    output_colourspace: Colourspace = F("sRGB", desc="Colour space of exported files, as the preview is always sRGB")


class Output(Base):
    schema_version: int = F(SCHEMA_VERSION, ge=1)
    type: Literal["output"] = "output"
    id: str = F(..., pattern=PRESET_ID_PATTERN)
    name: str = F("")
    group: str = F("", desc="Heading in the preset list")
    notes: str = _notes()
    inherits: str | None = F(None)
    mode: Literal["scan", "print"] = F("scan", desc="Simulate scanning the film, or printing it on paper")
    scan: Scan | None = F(None)
    print: Print | None = F(None)

    @property
    def colourspace(self) -> str:
        """Colour space of exported files."""
        part = self.scan if self.mode == "scan" else self.print
        return part.output_colourspace if part is not None else "sRGB"


# --------------------------------------------------------------------------
# Session (§4.7)
# --------------------------------------------------------------------------


class Noise(Base):
    denoise_strength: float = F(
        0.0, ge=0, le=1, soft=(0, 1), step=0.01,
        desc="Camera noise reduction before the film, 0 = off",
    )


class Highlights(Base):
    reconstruction: Literal["none", "inpaint", "extend"] = F("none", desc="Clipped highlights, inpaint = colour from the surroundings, extend = also estimates brightness, up to 2 stops")


class LensPoint(Base):
    focal_mm: float = F(..., unit="mm", gt=0, desc="Focal length it was measured at")
    model: Literal["poly3", "poly5", "ptlens"] = F(..., desc="Lensfun distortion model")
    coefficients: list[float] = F(..., min_length=1, max_length=3, desc="k1, or k1 and k2, or a, b and c")


class LensProfile(Base):
    name: str = F(..., desc="Lens the profile was measured with")
    crop_factor: float = F(..., gt=0, desc="Crop factor of the camera it was measured with")
    aspect: float = F(1.5, gt=0, desc="Aspect ratio of the camera it was measured with")
    points: list[LensPoint] = F(..., min_length=1, desc="Distortion at each measured focal length")


class Lens(Base):
    correction: Literal["none", "embedded", "lensfun", "manual"] = F(
        "none", desc="Lens distortion correction, embedded = profile in the RAW file, lensfun = the chosen lens, manual = k1 and k2")
    profile: LensProfile | None = F(None, desc="The chosen lens, kept with the image")
    focal_length_mm: float | None = F(None, unit="mm", ge=1, le=5000, soft=(8, 400), step=0.5, desc="Focal length including any speed booster or teleconverter, blank = k1 and k2 relative to the image corner")
    sensor_width_mm: float = F(23.5, unit="mm", ge=1, le=300, soft=(4, 60), step=0.1, desc="Long edge of the sensor: 23.5 = APS-C, 36 = full frame, 43.8 = med format/GFX, 17.3 = Micro Four Thirds")
    k1: float = F(0.0, ge=-50, le=50, soft=(-0.12, 0.12), step=0.001, desc="Main distortion term, negative values correct barrel, positive values correct pincushion")
    k2: float = F(0.0, ge=-1000, le=1000, soft=(-0.05, 0.05), step=0.001, desc="Distortion term for the corners")
    fill_frame: bool = F(True, desc="Scale the corrected image to fill the frame without empty edges")


class CameraCurves(Base):
    file: str = F(..., desc="The file they were read from")
    start_nm: float = F(..., unit="nm", desc="First wavelength")
    step_nm: float = F(..., unit="nm", gt=0, desc="Wavelength step")
    red: list[float] = F(..., desc="Sensitivity of the red channel")
    green: list[float] = F(..., desc="Sensitivity of the green channel")
    blue: list[float] = F(..., desc="Sensitivity of the blue channel")


class Infrared(Base):
    lens_filter: Literal["film", "none", "12", "25", "89B", "87", "87C"] = F(
        "film", desc="Filter on the lens, film = the one meant for the film, 12 = yellow, 25 = red, 89B / 87 / 87C = only infrared, exposure is corrected")
    foliage: float = F(5.5, ge=0, le=12, soft=(1, 8), step=0.1,
                       desc="How bright plants are in infrared, compared with green light")


class Tone(Base):
    brightness: float = F(1.0, ge=0, le=8, soft=(0.25, 2), step=0.01, desc="Light after contrast and gamma, before the film: 1 = unchanged, 2 = one stop more. Unlike Exposure, it doesn't show in the before view")
    contrast: float = F(1.0, ge=0.1, le=4, soft=(0.5, 2), step=0.01, desc="Contrast before the film, around mid-grey")
    highlights: float = F(0.0, ge=-2, le=4, soft=(-2, 4), step=0.5, desc="Contrast of the tones above mid-grey, before the film: positive = harder and brighter, negative = softer and darker")
    shadows: float = F(0.0, ge=-2, le=4, soft=(-2, 4), step=0.5, desc="Contrast of the tones below mid-grey, before the film: positive = harder and darker, negative = softer and brighter")
    gamma: float = F(1.0, ge=0.1, le=5, soft=(0.5, 2), step=0.01, desc="Gamma before the film where values above 1 lift shadows and mid-tones")
    saturation: float = F(1.0, ge=0, le=4, soft=(0, 2), step=0.01, desc="Saturation before the film")
    hue: float = F(0.0, unit="°", ge=-180, le=180, soft=(-180, 180), step=1, desc="Hue shift before the film simulation")


class Input(Base):
    path: str | None = F(None, desc="RAW (or TIFF/PNG) file")
    exposure_offset_ev: float = F(0.0, unit="EV", ge=-12, le=12, soft=(-10, 10), step=0.1, desc="Light before contrast and tone, +1 = one stop more, also applied to the before view")
    white_balance: Literal["none", "as_shot", "temperature", "custom"] = F(
        "none", desc="Filter in front of the film, none = no filter, so daylight is neutral as on daylight film, as shot = the camera's white balance, temperature = temperature and tint, custom = multipliers or the neutral picker"
    )
    custom_wb: tuple[float, float, float] | None = F(None, desc="RGB multipliers for custom white balance, relative to daylight")
    wb_temperature_k: float = F(6500.0, unit="K", ge=1800, le=25000, soft=(2000, 10000), step=50, desc="Colour temperature that becomes neutral, 6500 = no filter; lower is cooler/blue, higher is warmer/red")
    wb_tint: float = F(0.0, ge=-150, le=150, soft=(-100, 100), step=1, desc="Positive makes the picture more magenta, negative greener")
    wb_red_ev: float = F(0.0, unit="EV", ge=-4, le=4, soft=(-1, 1), step=0.01, desc="Adds red light to the white balance")
    wb_blue_ev: float = F(0.0, unit="EV", ge=-4, le=4, soft=(-1, 1), step=0.01, desc="Adds blue light to the white balance")
    daylight_filter: bool = F(False, desc="Orange filter for daylight pictures on tungsten film")
    noise: Noise = F(default_factory=Noise)
    highlights: Highlights = F(default_factory=Highlights)
    lens: Lens = F(default_factory=Lens)
    tone: Tone = F(default_factory=Tone)
    infrared: Infrared = F(default_factory=Infrared)
    camera_spectral_sensitivity: str | None = F(None, desc="Measured camera SSF CSV, used with Camera SSF: wavelength in nm, red, green, blue")
    camera_ssf_curves: CameraCurves | None = F(None, desc="The curves from the camera SSF file, kept with the image")
    spectral_upsampling: Literal["smooth", "placeholder", "smits", "jakob_hanika", "camera_ssf"] = F(
        "jakob_hanika",
        desc="How RGB becomes a spectrum, greys are the same with all, Camera SSF is RAW only",
    )


class FilmFormat(Base):
    label: str = F("135", desc="Format name.")
    width_mm: float = F(
        36, unit="mm", gt=0, le=500, soft=(8, 254), step=0.5,
        desc="Long edge of the frame, a larger frame gives finer grain",
    )
    height_mm: float = F(
        24, unit="mm", gt=0, le=500, soft=(8, 254), step=0.5,
        desc="Short edge of the frame",
    )


class Variation(Base):
    on: bool = F(False, desc="Use the random differences")
    seed: int = F(1234, ge=0, desc="The same seed always gives the same differences")


class Film(Base):
    stock: str = F(..., desc="Stock preset id")
    format: FilmFormat = F(default_factory=FilmFormat)
    development: str = F(..., desc="Development preset id")
    exposure_time_s: float | None = F(None, unit="s", gt=0, le=100000, soft=(0.0001, 1000), step=1, desc="How long the film is exposed, long exposures lose speed and can shift colour (reciprocity failure), blank = no loss")
    stock_variation: Variation = F(default_factory=Variation, desc="Small manufacturing differences, up to ±2%: layer thickness, grain size and count, maximum density, couplers")
    development_variation: Variation = F(default_factory=Variation, desc="Human error in development, up to ±30 s but at most 15% of the time, exhaustion and fog up to ±2%")


class Overrides(Base):
    stock: dict[str, Any] = F({}, desc="Partial stock merged over the referenced stock")
    development: dict[str, Any] = F({}, desc="Partial development merged over the referenced development")
    output: dict[str, Any] = F({}, desc="Partial output merged over the referenced output")


class PresetCopies(Base):
    stock: dict[str, Any] | None = F(None, desc="The complete film stock preset")
    development: dict[str, Any] | None = F(None, desc="The complete development preset")
    output: dict[str, Any] | None = F(None, desc="The complete output preset")
    paper_stock: dict[str, Any] | None = F(None, desc="The complete paper printing stock preset")
    paper_development: dict[str, Any] | None = F(None, desc="The complete paper developer preset")


class Render(Base):
    preview_scale: float = F(
        0.5, gt=0, le=1, soft=(0.05, 1), step=0.025,
        desc="Preview size, 1 = full resolution, values above 0.5 can be slower; CPU dependent",
    )
    grain: Literal["analytic_preview", "monte_carlo"] = F("analytic_preview", desc="Analytic = fast, Monte Carlo = draws every grain, slow without a graphics card. Used for exports, previews are always analytic")
    seed: int = F(1234, ge=0, desc="Grain seed")


class Session(Base):
    schema_version: int = F(SCHEMA_VERSION, ge=1)
    type: Literal["session"] = "session"
    id: str = F(..., pattern=PRESET_ID_PATTERN)
    name: str = F("")
    group: str = F("", desc="Heading in the preset list")
    notes: str = _notes()
    inherits: str | None = F(None)
    input: Input = F(default_factory=Input)
    film: Film
    output: str = F(..., desc="Output preset id")
    overrides: Overrides = F(default_factory=Overrides)
    render: Render = F(default_factory=Render)
    based_on: str | None = F(None, desc="The session preset these settings were copied from")
    start: str | None = F(None, desc="Fingerprint of the settings as copied, shows whether the image was adjusted since")
    presets: PresetCopies = F(default_factory=PresetCopies, desc="Copies of the presets in use, later preset changes don't affect the image's changes")


PRESET_TYPES: dict[str, type[Base]] = {
    "stock": Stock,
    "development": Development,
    "output": Output,
    "session": Session,
}
TYPE_DIRS = {"stock": "stocks", "development": "development", "output": "output", "session": "sessions"}
ENVELOPE_KEYS = ("schema_version", "type", "id", "name", "notes", "inherits")

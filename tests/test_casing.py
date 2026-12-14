import pytest

from glean.casing import apply_casing, casing_style, is_shouted, recase_name, recase_person, recase_title


CHARNEY = "THE DYNAMICS OF LONG WAVES IN A BAROCLINIC WESTERLY CURRENT"
LAWRENCE = "LARGE AIR\u2010TEMPERATURE LAPSE\u2010RATES NEAR THE GROUND"
NAMIAS = "NATURE AND POSSIBLE CAUSES OF THE NORTHEASTERN UNITED STATES DROUGHT DURING 1962\u201365"


def test_shouted_requires_a_real_title():
    assert is_shouted(CHARNEY)
    assert is_shouted("THE QBO AND ENSO")
    assert not is_shouted("ENSO")
    assert not is_shouted("The Dynamics of Long Waves")
    assert not is_shouted("Attention and convection")


def test_style_follows_the_society():
    assert casing_style(journal="Journal of Meteorology", doi="10.1175/1520-0469(1947)004<0136:tdolwi>2.0.co;2") == "title"
    assert casing_style(journal="Journal of Climate", publisher="AMS") == "title"
    assert casing_style(journal="Reviews of Geophysics", publisher="American Geophysical Union (AGU)") == "title"
    assert casing_style(journal="The Astrophysical Journal") == "title"
    assert casing_style(journal="Annual Review of Physical Chemistry", doi="10.1146/annurev.physchem.48.1.785") == "title"
    assert casing_style(journal="Bulletin of the American Meteorological Society") == "title"
    assert casing_style(
        journal='"Bull. Am. Meteorol. Soc.\nBulletin of the American Meteorological Society"',
        publisher="American Meteorological Society",
    ) == "title"
    assert casing_style(journal="Weather and Forecasting") == "title"
    assert casing_style(journal="Weather and Climate Dynamics") == "sentence"
    assert casing_style(journal="Weather", publisher="Wiley", doi="10.1002/j.1477-8696.1972.tb04235.x") == "sentence"
    assert casing_style(journal="Climatic Change", doi="10.1023/a:1005314315270") == "sentence"
    assert casing_style(journal="Ecology", doi="10.1890/0012-9658(2002)083[0104:befcco]2.0.co;2") == "sentence"
    assert casing_style(journal="Nature") == "sentence"
    assert casing_style(publisher="Elsevier", doi="10.1016/b978-0-08-023252-2.50025-7") == "sentence"
    assert casing_style(journal="Some Unknown Letters") == "sentence"


def test_ams_titles_use_title_case():
    assert recase_title(CHARNEY, journal="Journal of Meteorology", doi="10.1175/x") == (
        "The Dynamics of Long Waves in a Baroclinic Westerly Current"
    )
    assert recase_title("ARCTIC SYNOPTIC ACTIVITY IN WINTER", journal="Journal of Meteorology") == (
        "Arctic Synoptic Activity in Winter"
    )
    assert recase_title("STRATOSPHERIC AEROSOLS", journal="Journal of Meteorology") == (
        "Stratospheric Aerosols"
    )
    assert recase_title("THE ARCTIC CIRCULATION IN SUMMER", journal="Journal of Meteorology") == (
        "The Arctic Circulation in Summer"
    )
    assert recase_title(
        "THE TEMPERATURE DEPENDENCE OF OZONE RADIATIONAL HEATING RATES IN THE VICINITY OF THE MESOPEAK",
        journal="Journal of Meteorology",
    ) == "The Temperature Dependence of Ozone Radiational Heating Rates in the Vicinity of the Mesopeak"
    assert recase_title(
        "THE ROLE OF VERTICAL MOTIONS IN OZONE-WEATHER RELATIONSHIPS",
        journal="Journal of Meteorology",
    ) == "The Role of Vertical Motions in Ozone-Weather Relationships"
    assert recase_title(NAMIAS, journal="Monthly Weather Review", doi="10.1175/x") == (
        "Nature and Possible Causes of the Northeastern United States Drought During 1962\u201365"
    )
    assert recase_title(
        "DECONSTRUCTING FACTORS CONTRIBUTING TO THE 2018 FIRE WEATHER IN QUEENSLAND, AUSTRALIA",
        publisher="American Meteorological Society",
    ) == "Deconstructing Factors Contributing to the 2018 Fire Weather in Queensland, Australia"


def test_other_title_case_societies():
    assert recase_title("ADVANCED SPECTRAL METHODS FOR CLIMATIC TIME SERIES", journal="Reviews of Geophysics") == (
        "Advanced Spectral Methods for Climatic Time Series"
    )
    assert recase_title("WATER VAPOR AND THE DYNAMICS OF CLIMATE CHANGES", doi="10.1029/2009rg000302") == (
        "Water Vapor and the Dynamics of Climate Changes"
    )
    assert recase_title(
        "THE EXTRATROPICAL UPPER TROPOSPHERE AND LOWER STRATOSPHERE",
        journal="Reviews of Geophysics",
    ) == "The Extratropical Upper Troposphere and Lower Stratosphere"
    assert recase_title(
        "EQUATORIAL SUPERROTATION ON TIDALLY LOCKED EXOPLANETS",
        journal="The Astrophysical Journal",
    ) == "Equatorial Superrotation on Tidally Locked Exoplanets"
    assert recase_title(
        "TRANSITIONS IN THE CLOUD COMPOSITION OF HOT JUPITERS",
        journal="The Astrophysical Journal",
    ) == "Transitions in the Cloud Composition of Hot Jupiters"
    assert recase_title(
        "MICROPHYSICS AND HETEROGENEOUS CHEMISTRY OF POLAR STRATOSPHERIC CLOUDS",
        doi="10.1146/annurev.physchem.48.1.785",
    ) == "Microphysics and Heterogeneous Chemistry of Polar Stratospheric Clouds"


def test_sentence_case_keeps_names_and_formulas():
    assert recase_title(LAWRENCE, journal="Weather", publisher="Wiley") == (
        "Large air\u2010temperature lapse\u2010rates near the ground"
    )
    assert recase_title(
        "THE EFFECTS OF DOUBLING THE CO2 CONCENTRATION ON RADIATIVE-CONVECTIVE EQUILIBRIUM",
        publisher="Elsevier",
    ) == "The effects of doubling the CO2 concentration on radiative-convective equilibrium"
    assert recase_title(
        "WINTER ATLANTIC CLIMATE AND SNOWFALL IN THE SOUTH AND CENTRAL APPALACHIANS",
        journal="Physical Geography",
    ) == "Winter Atlantic climate and snowfall in the South and Central Appalachians"
    assert recase_title(
        "DECADAL VARIATIONS IN CLIMATE ASSOCIATED WITH THE NORTH ATLANTIC OSCILLATION",
        journal="Climatic Change",
    ) == "Decadal variations in climate associated with the North Atlantic Oscillation"
    assert recase_title(
        "BELOWGROUND ECTOMYCORRHIZAL FUNGAL COMMUNITY CHANGE OVER A NITROGEN DEPOSITION GRADIENT IN ALASKA",
        journal="Ecology",
    ) == "Belowground ectomycorrhizal fungal community change over a nitrogen deposition gradient in Alaska"
    assert recase_title(
        "SUB-GRID-SCALE TOPOGRAPHY AND THE SIMULATION OF NORTHERN HEMISPHERE SNOW COVER",
        journal="International Journal of Climatology",
    ) == "Sub-grid-scale topography and the simulation of Northern Hemisphere snow cover"
    assert recase_title(
        "STATISTICAL PRINCIPLES OF INVERSION THEORY",
        doi="10.1016/b978-0-12-208450-8.50010-2",
    ) == "Statistical principles of inversion theory"


def test_acronyms_and_subtitles_survive():
    assert apply_casing("THE QBO AND ENSO: PART II", "title") == "The QBO and ENSO: Part II"
    assert apply_casing("ON THE ROLE OF CMIP6", "title") == "On the Role of CMIP6"
    assert apply_casing("WAVES: A STUDY OF EARTH'S JET", "sentence") == "Waves: A study of Earth's jet"
    assert recase_title("The QBO and ENSO", journal="Journal of Climate") == "The QBO and ENSO"


def test_recasing_is_stable():
    once = recase_title(CHARNEY, journal="Journal of Meteorology")
    assert recase_title(once, journal="Journal of Meteorology") == once


@pytest.mark.parametrize("family, expected", [
    ("NAMIAS", "Namias"),
    ("HURRELL", "Hurrell"),
    ("WALLAND", "Walland"),
    ("SIMMONDS", "Simmonds"),
    ("VAN LOON", "van Loon"),
    ("DE ANGELIS", "de Angelis"),
    ("HÉROULT", "Héroult"),
    ("OTA", "Ota"),
    ("LIU", "Liu"),
    ("LI", "Li"),
    ("MCDONALD", "McDonald"),
    ("MACHADO", "Machado"),
    ("O'BRIEN", "O'Brien"),
    ("D’ARRIGO", "D’Arrigo"),
    ("IPCC", "IPCC"),
    ("FAO", "FAO"),
    ("DEIJ", "DEIJ"),
    ("KC", "KC"),
    ("Hoskins", "Hoskins"),
    ("van Loon", "van Loon"),
    ("LlNDZEN", "LlNDZEN"),
])
def test_recase_family_name(family, expected):
    assert recase_name(family, role="family") == expected
    assert recase_name(expected, role="family") == expected


@pytest.mark.parametrize("given, expected", [
    ("JEROME", "Jerome"),
    ("HARRY", "Harry"),
    ("IAN", "Ian"),
    ("BRIAN J", "Brian J"),
    ("RICHARD S.", "Richard S."),
    ("I. COLIN", "I. Colin"),
    ("CRAIG V. M.", "Craig V. M."),
    ("YAN\u2010SHIH", "Yan\u2010Shih"),
    ("BELINDA E.", "Belinda E."),
    ("JF.", "JF."),
    ("TC", "TC"),
    ("ENC", "ENC"),
    ("J. G.", "J. G."),
    ("P.M.S.", "P.M.S."),
    ("I.M.S.K.", "I.M.S.K."),
    ("V.W.J.H.", "V.W.J.H."),
    ("J.S.A", "J.S.A"),
    ("Yayoi", "Yayoi"),
])
def test_recase_given_name(given, expected):
    assert recase_name(given, role="given") == expected
    assert recase_name(expected, role="given") == expected


def test_project_acronym_given_names_stay_upper():
    assert recase_person("Community", "SIMIP") == ("Community", "SIMIP")
    assert recase_person("Team", "IAGOS") == ("Team", "IAGOS")
    assert recase_person("KC", "Samir") == ("KC", "Samir")
    assert recase_person("NAMIAS", "JEROME") == ("Namias", "Jerome")

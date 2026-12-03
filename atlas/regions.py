"""Country centroids (lat, lon) and continent grouping for 'nearest places' logic. Approximate; used only for distance ranking."""
import math

C = {
 "Zimbabwe": (-19.0, 29.2, "Africa"), "South Africa": (-30.6, 22.9, "Africa"), "Zambia": (-13.1, 27.8, "Africa"), "Botswana": (-22.3, 24.7, "Africa"),
 "Mozambique": (-18.7, 35.5, "Africa"), "Malawi": (-13.3, 34.3, "Africa"), "Namibia": (-22.6, 17.1, "Africa"), "Tanzania": (-6.4, 34.9, "Africa"),
 "Kenya": (0.0, 37.9, "Africa"), "Uganda": (1.4, 32.3, "Africa"), "Ethiopia": (9.1, 40.5, "Africa"), "Nigeria": (9.1, 8.7, "Africa"),
 "Ghana": (7.9, -1.0, "Africa"), "Egypt": (26.8, 30.8, "Africa"), "Tunisia": (33.9, 9.5, "Africa"), "Morocco": (31.8, -7.1, "Africa"),
 "Algeria": (28.0, 1.7, "Africa"), "Rwanda": (-1.9, 29.9, "Africa"), "Democratic Republic of the Congo": (-4.0, 21.8, "Africa"),
 "United States": (39.8, -98.6, "North America"), "Canada": (56.1, -106.3, "North America"), "Mexico": (23.6, -102.5, "North America"),
 "Brazil": (-14.2, -51.9, "South America"), "Argentina": (-38.4, -63.6, "South America"), "Colombia": (4.6, -74.3, "South America"),
 "United Kingdom": (54.0, -2.0, "Europe"), "France": (46.2, 2.2, "Europe"), "Germany": (51.2, 10.5, "Europe"), "Italy": (41.9, 12.6, "Europe"),
 "Spain": (40.5, -3.7, "Europe"), "Netherlands": (52.1, 5.3, "Europe"), "Belgium": (50.5, 4.5, "Europe"), "Denmark": (56.3, 9.5, "Europe"),
 "Sweden": (60.1, 18.6, "Europe"), "Switzerland": (46.8, 8.2, "Europe"), "Austria": (47.5, 14.6, "Europe"), "Poland": (51.9, 19.1, "Europe"),
 "Turkey": (38.9, 35.2, "Asia"), "Israel": (31.0, 34.9, "Asia"), "India": (20.6, 78.9, "Asia"), "China": (35.9, 104.2, "Asia"),
 "Japan": (36.2, 138.3, "Asia"), "South Korea": (35.9, 127.8, "Asia"), "Taiwan": (23.7, 121.0, "Asia"), "Thailand": (15.9, 100.9, "Asia"),
 "Myanmar": (21.9, 95.9, "Asia"), "Saudi Arabia": (23.9, 45.1, "Asia"), "Australia": (-25.3, 133.8, "Oceania"),
}
ALIAS = {"USA": "United States", "US": "United States", "UK": "United Kingdom", "DR Congo": "Democratic Republic of the Congo"}


def norm(c):
    c = (c or "").strip()
    return ALIAS.get(c, c)


def centroid(country):
    return C.get(norm(country), (None, None, None))


def km(a, b):
    (la1, lo1), (la2, lo2) = a, b
    p = math.pi / 180
    h = math.sin((la2 - la1) * p / 2) ** 2 + math.cos(la1 * p) * math.cos(la2 * p) * math.sin((lo2 - lo1) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))

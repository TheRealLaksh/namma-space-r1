"""Writes docs/places_venue3.json: the searchable places of the finals venue, each marked on a real video frame."""
import json
from pathlib import Path

P = [  # id, name, category, frame, pixel, description, other words people search for
    ("stage", "Stage", "area", 582, (790, 660), "Raised wooden stage at the front of the hall.", "platform podium performance front"),
    ("stage-screen", "Stage screen", "equipment", 723, (730, 680), "Large dark screen at the back of the stage.", "display projector led wall"),
    ("stage-steps", "Stage steps", "access", 55, (922, 744), "Wooden steps up to the stage, on the left side.", "stairs to stage climb"),
    ("left-aisle", "Left aisle", "area", 1040, (480, 570), "Stepped aisle on the left as you face the stage, leading to Door A.", "steps walkway"),
    ("right-aisle", "Right aisle", "area", 2746, (650, 590), "Stepped aisle on the right as you face the stage, leading to Door B.", "steps walkway"),
    ("door-a", "Door A", "access", 397, (762, 385), "Back left hall door, above the steps near the long corridor.", "hall entrance exit left door fire exit"),
    ("door-b", "Door B", "access", 2856, (861, 390), "Back right hall door, above the steps on the glass side.", "hall entrance exit right door fire exit"),
    ("control-room", "Control room window", "equipment", 2746, (1254, 186), "Window of the sound and light control room in the back wall.", "sound light booth operator av"),
    ("front-exit", "Front fire exit", "safety", 999, (628, 570), "Door beside the stage on the left, under a Fire Exit sign.", "emergency exit way out"),
    ("backstage-door", "Backstage door", "access", 582, (417, 353), "Door at the left side of the stage, behind the panels.", "green room side door"),
    ("extinguisher-right", "Fire extinguisher, right aisle", "safety", 2746, (382, 600), "Powder extinguisher by the right aisle wall.", "fire safety cylinder"),
    ("extinguisher-left", "Fire extinguisher, left aisle", "safety", 1040, (743, 499), "Powder extinguisher by the left aisle wall.", "fire safety cylinder"),
    ("extinguisher-stage", "Fire extinguisher, stage", "safety", 655, (558, 650), "Powder extinguisher standing on the stage floor, behind the side panels.", "fire safety cylinder"),
    ("counter", "Lobby counter", "furniture", 2080, (716, 643), "Curved blue counter in the middle of the lobby.", "reception help desk information blue"),
    ("lifts", "Lifts", "access", 1717, (440, 536), "Two lifts on the third floor lobby.", "elevator elevators lift"),
    ("evacuation-plan", "Evacuation plan, lifts", "safety", 1610, (957, 301), "Third floor emergency evacuation plan beside the lifts.", "map floor plan emergency"),
    ("gents", "Gents toilet", "amenity", 1610, (1530, 170), "Gents toilet in the passage beside the lifts.", "men washroom restroom bathroom loo"),
    ("accessible-toilet", "Accessible toilet", "amenity", 1536, (734, 292), "Wheelchair accessible toilet, between the gents and ladies.", "wheelchair disabled washroom restroom bathroom"),
    ("ladies", "Ladies toilet", "amenity", 1536, (1461, 223), "Ladies toilet in the passage beside the lifts.", "women washroom restroom bathroom loo"),
    ("extinguisher-toilets", "Fire extinguisher, toilets", "safety", 1536, (473, 518), "Extinguisher on the toilets passage wall.", "fire safety cylinder"),
    ("fire-stairs", "Fire stairs", "safety", 1728, (1139, 343), "White push-bar door to the staircase, beside the lifts.", "staircase emergency exit stairs way down"),
    ("hose-cabinet", "Fire hose cabinet, lobby", "safety", 1728, (496, 256), "Red fire hose cabinet near the fire stairs.", "hose reel fire box"),
    ("bins", "Waste bins", "amenity", 1938, (734, 743), "Dry, wet and recycling bins by the white wall.", "dustbin trash garbage recycle"),
    ("glass-side", "Glass side", "area", 2455, (1106, 465), "Railing and tall windows looking over the trees.", "window view balcony railing"),
    ("electrical-shaft", "Electrical shaft", "equipment", 1516, (1060, 150), "Electrical shaft at the end of the toilets passage.", "power cupboard"),
    ("extinguisher-corridor", "Fire extinguisher, corridor", "safety", 1217, (757, 379), "Extinguisher where the long corridor begins.", "fire safety cylinder"),
    ("evacuation-plan-corridor", "Evacuation plan, corridor", "safety", 1270, (1476, 240), "Evacuation plan on the long corridor wall.", "map floor plan emergency"),
    ("hose-cabinet-corridor", "Fire hose cabinet, corridor", "safety", 1276, (951, 400), "Red fire hose cabinet at the far end of the long corridor.", "hose reel fire box"),
    ("fire-stairs-corridor", "Fire stairs, corridor", "safety", 1276, (80, 610), "Push-bar staircase door at the far end of the long corridor.", "staircase emergency exit stairs"),
]
WIDE = {"fire-stairs-corridor": 110}   # a plain white door: few points, so look further around the push bar
FAR = {"stage-screen", "backstage-door"}                 # large or far things: stand where the frame was filmed
out = {"venue": "New SAC, third floor, IIT Bombay: hall, lobby and corridors (team Claudus capture, 16 December 2026)",
       "note": "Each place was marked on a real video frame; scripts/pois_from_frames.py lifts the pixel to 3D with the solved points around it.",
       "pois": [{"id": i, "name": n, "category": c, "aliases": a.split(), "description": d, "frame": f"frame_{f:05d}.jpg", "pixel": list(p), "radius": WIDE.get(i, 45), **({"stand": "frame"} if i in FAR else {})}
                for i, n, c, f, p, d, a in P]}
Path(__file__).with_name("places_venue3.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
print(len(P), "places")

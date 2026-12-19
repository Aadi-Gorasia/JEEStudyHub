"""Chapter names used for matching source headings and official notices."""
import re
from difflib import SequenceMatcher
from functools import lru_cache

TOPICS = {
"Physics": ["Units Dimensions and Error Analysis","Kinematics","Laws of Motion","Work Energy and Power",
"Centre of Mass","Rotational Motion","Gravitation","Mechanical Properties of Solids","Elasticity",
"Fluids","Surface Tension","Viscosity","Thermal Properties of Matter","Thermodynamics",
"Heat Transfer","Kinetic Theory","Oscillations","Waves","Electrostatics","Current Electricity",
"Capacitance","Magnetic Effects of Current","Electromagnetic Induction","Alternating Current",
"Ray Optics","Wave Optics","Modern Physics","Semiconductors","Experimental Physics"],
"Chemistry": ["Mole Concept","Atomic Structure","Periodic Classification","Chemical Bonding",
"States of Matter","Thermodynamics","Chemical Equilibrium","Ionic Equilibrium","Redox Reactions",
"Electrochemistry","Chemical Kinetics","Solutions","Solid State","Surface Chemistry","S Block",
"P Block","D Block","F Block","Coordination Compounds","IUPAC Nomenclature","Isomerism",
"General Organic Chemistry","Hydrocarbons","Haloalkanes","Alcohols Phenols and Ethers",
"Aldehydes and Ketones","Carboxylic Acids","Amines","Biomolecules","Nitrogen Family"],
"Mathematics": ["Sets and Relations","Functions","Trigonometry","Complex Numbers","Quadratic Equations",
"Sequences and Series","Binomial Theorem","Permutations and Combinations","Mathematical Induction",
"Straight Lines","Circle","Parabola","Ellipse","Hyperbola","Matrices","Determinants",
"Limits","Continuity and Differentiability","Differentiation","Applications of Derivatives",
"Indefinite Integration","Definite Integration","Differential Equations","Vectors","Three Dimensional Geometry",
"Probability","Statistics","Linear Programming"]
}
ALIASES = {
"Mechanical Properties of Solids":["elasticity","mechanical properties of solids"],

"Surface Tension":["surface tension","surface energy"],
"Oscillations":["shm","simple harmonic motion"],

"Viscosity":["viscosity","coefficient of viscosity"],
"Ionic Equilibrium":["ionic equilibrium","lonic equilibrium"],
"IUPAC Nomenclature":["iupac","iupac nomenclature"],
"Binomial Theorem":["binomial theorem","binomiul theorem","binomiol theorem","binomiql theorem"],
"Permutations and Combinations":["permutations and combinations","permutation and combination","pnc"],
"Sequences and Series":["sequence and series","sequences and series","sequences"],
"Centre of Mass":["centre of mass","center of mass","com","conservation of linear momentum"],
"Straight Lines":["straight line","st line","st lines"],
"Circle":["circles"],
"Trigonometry":["trigonometric equation","trigonometric equations","trigonometric ratios and identities","trigo"],
"Ionic Equilibrium":["ionic eqb","ionic eqbm","ionic equilibrium","ionics"],
"Binomial Theorem":["binomial","binomial theorem"],
"Fluids":["fluid statics","fluid dynamics","mechanical properties of fluids","fluid mechanics","fluid"],
"Thermodynamics":["thermochemistry","chemical thermodynamics"],
"Chemical Bonding":["fajan s rule","fajans rule","hybridisation","hybridization","vbt"],
"Periodic Classification":["peridoic table","periodic table"],
"Redox Reactions":["redox"],
"Mole Concept":["mole"],
"States of Matter":["gaseous state","gases"],
"P Block":["nitrogen oxygen family","nitrogen and oxygen family"],
"Quadratic Equations":["quadratic equation"],
"Electrochemistry":["electrochem"],
"Electrostatics":["electrostats"],
"Complex Numbers":["complex"],
"Kinetic Theory":["ktg"],
"Statistics":["stats"],
"Three Dimensional Geometry":["3d geometry","3d"],

"Nitrogen Family":["nitrogen family","group 15 elements","pnictogens"],
}
SUBJECTS = ("Physics","Chemistry","Mathematics")

def normalize(s):
    return " ".join(re.findall(r"[a-z0-9]+", (s or "").lower()))

@lru_cache(maxsize=32768)
def topic_match(text, subject, *, fuzzy=False):
    value=normalize(text)
    hits=[]
    for topic in TOPICS.get(subject,[]):
        names=[topic,*ALIASES.get(topic,[])]
        for name in names:
            n=normalize(name)
            if re.search(r"\b"+re.escape(n)+r"\b",value):
                hits.append((len(n),topic));break
            if fuzzy and len(n)>10:
                for segment in re.split(r"[|;\n]",(text or "")[:180]):
                    if SequenceMatcher(None,normalize(segment),n).ratio()>.82:
                        hits.append((len(n),topic));break
    return max(hits,default=(0,None))[1]

def subject_match(text):
    s=normalize(text)
    direct=[x for x,pattern in [("Physics",r"\bphysics\b|\bphy\b"),("Chemistry",r"\bchemistry\b|\bchem\b"),
                                  ("Mathematics",r"\bmaths?\b|\bmathematics\b")] if re.search(pattern,s)]
    if len(direct)==1:return direct[0]
    matches=[x for x in SUBJECTS if topic_match(text,x)]
    return matches[0] if len(matches)==1 else None

def kind_match(name, path="", status=""):
    text=normalize(name)
    if re.search(r"\b(solution|solutions|answer key|answers|ans key|hints|soln|solns|sol)\b",text):return "key"
    if re.search(r"\b(timetable|time table|schedule|doubt forum)\b",text):return "timetable"
    if re.search(r"\b(lecture|notes|handout|theory)\b",text):return "notes"
    if re.search(r"\bdpp\s*\d*\b",text):return "dpp"
    if re.search(r"\b(homework|worksheet|practice|questions|subjective|objective|assignment|sheet|qs|avasthi|n awathi)\b",text):return "practice"
    if "modules" in str(path).lower():return "module"
    return "other"

def question_topic(text,subject):
    """Strong question cues override a broad running header."""
    if subject=="Physics":
        patterns=[
          ("Mechanical Properties of Solids",r"young.?s modulus|shear modulus|bulk modulus|elasticity|stretching (?:a |an |another )?wire|suspended from a wire|stress and strain|rubber cord|elongation|3Y\s*=\s*K"),
          ("Surface Tension",r"surface tension|capillary|angle of contact|surface energy|soap bubble"),
          ("Viscosity",r"viscosity|viscous|stokes.? law|terminal velocity|falls through a syrup|sphere is dropped|small drop of water falls|spherical solid ball is dropped"),
          ("Fluids",r"bernoulli|buoyant|buoyancy|hydrostatic")]
        for topic,pattern in patterns:
            if re.search(pattern,text,re.I):return topic
    return None

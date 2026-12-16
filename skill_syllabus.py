"""The JEE syllabus the Skill Tree page is drawn from.  JEE Main (NTA, 2027 list) and JEE Advanced (IIT, 2026 list) MERGED.

How to edit (this is the only place the syllabus lives):
  * one line = one chapter:   class|subject|Chapter name|topic; topic; topic
  * a topic (or the whole chapter name) can end with a tag:
        {a}  = JEE Advanced only      {m}  = JEE Main only      no tag = in both
    A tag on the chapter name goes to every topic of it that has no tag of its own.
  * ids are made from the names (chapter: 11m-sets, topic: 11m-sets-power-set ...) and the database stores the ids,
    so RENAMING a topic would lose what players saved on it. To rename safely, keep the old id by adding  =old-id-slug
    at the end:   "Union of sets =union"   (the part after the = is used instead of the name for the id).
  * deleting a topic hides it (what players saved stays in the database, unused).

The tags are the best match between the two official lists, not an official statement. Check them in the review.
"""
import re

SUBJECTS = ("physics", "chemistry", "maths")
SUBJECT_NAMES = {"physics": "Physics", "chemistry": "Chemistry", "maths": "Maths"}
GRADES = ("11", "12")

_RAW = """
11|physics|Units and Measurements|SI units and dimensions; Dimensional analysis and its uses; Significant figures and least count; Errors in measurement
11|physics|Motion in a Straight Line|Position, velocity and acceleration; Uniformly accelerated motion; Motion graphs (x-t, v-t, a-t); Free fall
11|physics|Motion in a Plane|Vectors: addition, resolution and products; Relative velocity; Projectile motion; Uniform circular motion
11|physics|Laws of Motion|Newton's three laws; Free-body diagrams, pulleys and constraints; Friction: static, kinetic and rolling; Dynamics of circular motion; Impulse and momentum conservation; Accelerated frames and pseudo force {a}
11|physics|Work, Energy and Power|Work by constant and variable forces; Work-energy theorem; Potential energy and conservative forces; Spring energy; Power; Conservation of mechanical energy
11|physics|Centre of Mass and Collisions|Centre of mass of systems and rigid bodies; Motion of the centre of mass; Elastic and inelastic collisions; Collisions in one and two dimensions
11|physics|Rotational Motion|Torque and angular momentum; Moment of inertia and radius of gyration; Parallel and perpendicular axes theorems; Rotation about a fixed axis; Conservation of angular momentum; Rolling without slipping {a}; Equilibrium of rigid bodies {a}; Collision of point masses with rigid bodies {a}
11|physics|Gravitation|Universal law and variation of g; Gravitational field and potential; Escape and orbital velocity; Kepler's laws; Satellites and geostationary orbits
11|physics|Mechanical Properties of Solids|Stress, strain and Hooke's law; Young's, bulk and rigidity moduli; Elastic potential energy
11|physics|Mechanical Properties of Fluids|Pressure and Pascal's law; Buoyancy {a}; Equation of continuity and Bernoulli's principle; Viscosity, Stokes' law and terminal velocity; Surface tension, contact angle and capillarity
11|physics|Thermal Properties of Matter|Temperature and thermal expansion; Calorimetry and latent heat; Conduction, convection and radiation; Newton's law of cooling {a}; Blackbody radiation: Kirchhoff, Wien and Stefan laws {a}
11|physics|Thermodynamics|Zeroth law, heat, work and internal energy; First law and its applications; Isothermal and adiabatic processes; Second law, reversible and irreversible processes; Carnot engine and efficiency {a}
11|physics|Kinetic Theory of Gases|Ideal gas equation; Pressure, rms speed and temperature; Specific heats of gases; Degrees of freedom and equipartition {m}; Mean free path and Avogadro's number {m}
11|physics|Oscillations|SHM equation and phase; Energy in SHM; Spring-mass system and simple pendulum; Angular SHM {a}; Damped and forced oscillations, resonance {a}
11|physics|Waves|Wave motion and progressive waves; Superposition and reflection; Standing waves in strings and air columns; Beats; Speed of sound in gases {a}; Doppler effect {a}
11|physics|Experimental Skills (Mechanics and Heat)|Vernier calipers and screw gauge; Simple pendulum; Young's modulus of a wire; Surface tension by capillary rise; Specific heat by method of mixtures; Speed of sound by resonance tube; Viscosity by terminal velocity {m}; Cooling curve {m}; Metre scale and moments {m}
12|physics|Electric Charges and Fields|Charge and Coulomb's law; Electric field and field lines; Electric dipole; Electric flux and Gauss's law
12|physics|Electrostatic Potential and Capacitance|Electric potential and equipotential surfaces; Potential energy of charge systems; Conductors, dielectrics and polarisation; Capacitors and their combinations; Energy stored in a capacitor
12|physics|Current Electricity|Current, drift velocity and Ohm's law; Resistivity and temperature dependence; Cells, emf and internal resistance; Kirchhoff's laws; Wheatstone bridge and metre bridge; Heating effect of current
12|physics|Moving Charges and Magnetism|Biot-Savart law; Ampere's law (wire and solenoid); Force on a moving charge in E and B fields; Force on a current-carrying conductor; Torque on a loop and the galvanometer
12|physics|Magnetism and Matter {m}|Bar magnet as a magnetic dipole; Magnetic properties of materials
12|physics|Electromagnetic Induction|Faraday's and Lenz's laws; Motional emf; Self and mutual inductance; RC, LR and LC circuits with DC {a}; Eddy currents {m}
12|physics|Alternating Current|AC, peak and rms values; Reactance and impedance; LCR series circuit and resonance; Power in AC circuits; AC generator and transformer {m}
12|physics|Electromagnetic Waves|Characteristics of electromagnetic waves; Electromagnetic spectrum and uses
12|physics|Ray Optics|Reflection at plane and spherical surfaces; Refraction and total internal reflection; Prism: deviation and dispersion; Lenses and lens formula; Combinations of mirrors and lenses; Optical instruments {m}
12|physics|Wave Optics|Huygens' principle; Young's double slit experiment; Single-slit diffraction; Polarisation and Brewster's law
12|physics|Dual Nature of Radiation and Matter|Photoelectric effect and Einstein's equation; Particle nature of light; de Broglie wavelength
12|physics|Atoms|Rutherford's model; Bohr model and hydrogen spectrum; Characteristic and continuous X-rays, Moseley's law {a}
12|physics|Nuclei|Nuclear size, mass defect and binding energy; Radioactivity and the decay law {a}; Half-life, mean life and decay constant {a}; Nuclear fission and fusion
12|physics|Semiconductor Electronics {m}|Semiconductors and the p-n junction diode; Special diodes: LED, photodiode, solar cell, Zener; Logic gates
12|physics|Experimental Skills (Electricity and Optics)|Ohm's law and resistance of a wire; Metre bridge; Focal length of mirror and lens (u-v method); Post office box {a}; Potentiometer {m}; Galvanometer: resistance and figure of merit {m}; Prism deviation graph {m}; Refractive index of a glass slab {m}; Diode and Zener characteristics {m}; Transistor, multimeter and components {m}
11|chemistry|Some Basic Concepts of Chemistry|Laws of chemical combination and Dalton's theory; Atomic and molecular masses; Mole concept; Empirical and molecular formulae; Stoichiometry and limiting reagent; Concentration terms: molarity, molality, mole fraction, normality
11|chemistry|Structure of Atom|Early atomic models and Bohr model; Hydrogen spectrum; Dual nature and uncertainty principle; Quantum numbers and orbitals; Filling rules: Aufbau, Pauli, Hund
11|chemistry|Classification of Elements and Periodicity|Modern periodic law and the periodic table; Atomic and ionic radii; Ionisation and electron gain enthalpy; Electronegativity, valence and oxidation states
11|chemistry|Chemical Bonding and Molecular Structure|Ionic bond and lattice enthalpy; Covalent bond, Fajans' rule and dipole moment; VSEPR and shapes of molecules; Valence bond theory and hybridisation; Molecular orbital theory; Resonance; Hydrogen bonding and metallic bonding
11|chemistry|States of Matter: Gases and Liquids {a}|Gas laws and the ideal gas equation; Deviation from ideality and van der Waals equation; Kinetic theory and molecular speeds; Partial pressures and diffusion; Intermolecular forces; Liquids: vapour pressure, surface tension, viscosity
11|chemistry|Chemical Thermodynamics|System, state functions and first law; Enthalpy, heat capacity and Hess's law; Enthalpies of different processes; Entropy and the second law; Gibbs energy and spontaneity
11|chemistry|Chemical Equilibrium|Law of mass action, Kp and Kc; Reaction quotient and direction of reaction; Le Chatelier's principle; Gibbs energy and equilibrium constant
11|chemistry|Ionic Equilibrium|Acids and bases: Arrhenius, Bronsted-Lowry, Lewis; Ionisation of weak acids and bases; pH and ionisation of water; Common ion effect and buffers; Hydrolysis of salts; Solubility product
11|chemistry|Redox Reactions|Oxidation number and redox concepts; Balancing redox equations; Redox titrations
11|chemistry|Hydrogen {a}|Position, isotopes and preparation; Hydrides and their types; Water and heavy water; Hydrogen peroxide; Hydrogen as a fuel
11|chemistry|s-Block Elements {a}|Alkali and alkaline earth metals: reactivity; Oxides, hydroxides, halides and salts; Anomalous behaviour of Li and Be; Compounds of sodium; Compounds of calcium
11|chemistry|p-Block Elements (Groups 13 and 14)|General trends and unique behaviour of B and C; Boron and aluminium compounds {a}; Carbon allotropes and oxides {a}; Silicon compounds: silicates, silicones, zeolites {a}
11|chemistry|Basic Principles of Organic Chemistry|Hybridisation, shapes and classification; IUPAC nomenclature; Structural isomerism; Stereoisomerism: optical and geometrical; Inductive, resonance and hyperconjugation effects; Reactive intermediates: carbocations, carbanions, free radicals; Acidity and basicity of organic compounds; Types of organic reactions {m}
11|chemistry|Hydrocarbons|Alkanes: preparation, conformations, halogenation; Alkenes: preparation and electrophilic addition; Alkynes: acidity and addition reactions; Benzene, aromaticity and electrophilic substitution; Directing effects of substituents
11|chemistry|Purification and Characterisation of Organic Compounds|Purification: crystallisation, distillation, chromatography {m}; Detection of N, S, halogens; Quantitative analysis and formula determination
11|chemistry|Environmental Chemistry {a}|Atmospheric pollution; Water and soil pollution; Pollution control and green chemistry
12|chemistry|Solutions|Concentration terms and Henry's law; Raoult's law and ideal/non-ideal solutions; Colligative properties; van't Hoff factor and abnormal molar mass
12|chemistry|Electrochemistry|Galvanic cells and electrode potentials; Nernst equation and Gibbs energy; Conductance and Kohlrausch's law; Batteries and fuel cells; Electrolysis and Faraday's laws {a}; Corrosion {a}
12|chemistry|Chemical Kinetics|Rate of reaction and rate law; Order and molecularity; Integrated rate laws and half-life; Arrhenius equation and activation energy; Collision theory; Catalysis: homogeneous, heterogeneous, enzyme {a}
12|chemistry|The Solid State {a}|Classification of solids and crystal systems; Unit cells and close packing (fcc, bcc, hcp); Radius ratio and ionic radii; Point defects
12|chemistry|Surface Chemistry {a}|Adsorption and isotherms; Colloids: types, preparation, properties; Emulsions, surfactants and micelles
12|chemistry|p-Block Elements (Groups 15 to 18)|General trends and unique behaviour of N, O, F; Group 15: nitrogen and phosphorus compounds {a}; Group 16: oxygen and sulfur compounds {a}; Group 17: halogens and interhalogens {a}; Group 18: noble gases and xenon compounds {a}
12|chemistry|d- and f-Block Elements|Electronic configuration and general trends; Oxidation states, colour and magnetic properties; Catalytic behaviour, alloys, interstitial compounds; Potassium dichromate and permanganate; Lanthanoids and actinoids
12|chemistry|Coordination Compounds|Werner's theory and terminology; IUPAC nomenclature; Isomerism; Bonding: VBT and crystal field theory; Colour and magnetic properties; Stability and metal carbonyls {a}
12|chemistry|General Principles of Isolation of Metals {a}|Ores and concentration; Thermodynamic principles of extraction; Extraction of Fe, Cu, Zn, Al, Ag, Au; Refining of metals
12|chemistry|Haloalkanes and Haloarenes|Nature of the C-X bond and preparation; SN1 and SN2 mechanisms; Elimination and rearrangement reactions; Grignard reagents {a}; Haloarenes and nucleophilic aromatic substitution; Uses and environmental effects {m}
12|chemistry|Alcohols, Phenols and Ethers|Alcohols: preparation and reactions; Phenols: acidity and electrophilic substitution; Reimer-Tiemann and Kolbe reactions; Ethers: Williamson synthesis and cleavage
12|chemistry|Aldehydes, Ketones and Carboxylic Acids|Preparation of carbonyl compounds; Nucleophilic addition reactions; Oxidation, reduction, Wolff-Kishner, Clemmensen; Aldol, Cannizzaro and haloform reactions; Carboxylic acids: acidity and reactions; Chemical tests to distinguish
12|chemistry|Amines|Preparation of amines; Basicity and reactions; Hoffmann bromamide, Gabriel and carbylamine reactions; Diazonium salts and coupling
12|chemistry|Biomolecules|Carbohydrates; Amino acids, peptides and proteins; Nucleic acids: DNA and RNA; Vitamins {m}; Enzymes {m}
12|chemistry|Polymers {a}|Types of polymerisation; Important polymers (nylon, Teflon, Bakelite, PVC); Natural rubber, cellulose and biodegradable polymers
12|chemistry|Chemistry in Everyday Life {a}|Drugs and drug-target interaction; Antacids, antihistamines, analgesics and other drug classes; Soaps and detergents; Artificial sweeteners
12|chemistry|Practical Chemistry and Salt Analysis|Qualitative analysis of cations; Qualitative analysis of anions; Detection of functional groups in organic compounds; Titrations with indicators {m}; Preparation of inorganic and organic compounds {m}; Enthalpy and kinetics experiments {m}
11|maths|Sets|Representation and types of sets; Subsets and power set; Union, intersection, complement and difference; De Morgan's laws and Venn diagrams; Cardinality problems; Symmetric difference {a}
11|maths|Relations|Cartesian product and ordered pairs; Types of relations; Equivalence relations; Domain, codomain and range of a relation
11|maths|Functions|Functions as mappings: domain and range; One-one, onto and into functions; Composition and inverse of functions; Even, odd and periodic functions; Special functions: modulus, greatest integer, polynomial, exponential, logarithmic
11|maths|Trigonometric Functions|Ratios, graphs and periodicity; Compound and multiple angle formulae; Sum-to-product formulae and identities; Trigonometric equations
11|maths|Complex Numbers|Algebra of complex numbers; Modulus, argument and polar form; Geometry on the Argand plane; Cube roots of unity and De Moivre's theorem; Triangle inequality {a}
11|maths|Quadratic Equations|Roots and nature of roots; Relation between roots and coefficients; Symmetric functions of roots; Quadratic inequalities and sign of an expression; Common roots
11|maths|Logarithms {a}|Definition and properties of logarithms; Logarithmic equations and inequalities
11|maths|Permutations and Combinations|Fundamental principle of counting; Permutations; Combinations; Arrangements with repetition and identical objects; Distributions and grouping
11|maths|Binomial Theorem|Binomial theorem for a positive integer; General and middle terms; Properties of binomial coefficients; Divisibility, remainders and approximations
11|maths|Sequences and Series|Arithmetic progression; Geometric progression and infinite GP; AM, GM and their inequality; Sums of n, n squared and n cubed; Arithmetico-geometric series and method of differences
11|maths|Straight Lines|Slope and forms of a line; Angle between two lines; Distance of a point from a line; Family of lines and concurrency; Angle bisectors; Triangle centres: centroid, orthocentre, incentre, circumcentre; Locus
11|maths|Circles|Standard and general equation of a circle; Tangent, normal and chord; Parametric form; Line-circle and circle-circle intersection; Radical axis and family of circles
11|maths|Parabola|Standard equation, focus and directrix; Parametric form; Tangent and normal; Chords and focal chords
11|maths|Ellipse|Standard equation, foci and eccentricity; Parametric form and auxiliary circle; Tangent and normal; Chords and director circle
11|maths|Hyperbola|Standard equation, foci and eccentricity; Parametric form; Tangent and normal; Asymptotes and rectangular hyperbola
11|maths|Limits|Limit of a function; Standard limits and algebraic methods; Limits of trigonometric, exponential and logarithmic functions; L'Hospital's rule {a}
11|maths|Statistics|Mean, median and mode; Mean deviation; Variance and standard deviation
11|maths|Probability (Basics)|Sample space and events; Addition and multiplication rules; Probability using permutations and combinations
12|maths|Inverse Trigonometric Functions|Principal values and domains; Graphs and properties; Identities and simplification
12|maths|Matrices|Types of matrices and their algebra; Transpose, symmetric and skew-symmetric matrices; Inverse of a matrix; Systems of linear equations and consistency
12|maths|Determinants|Evaluation and properties of determinants; Minors, cofactors and adjoint; Area of a triangle; Cramer's rule and consistency
12|maths|Continuity and Differentiability|Continuity of a function; Differentiability; Techniques of differentiation: chain rule, implicit, logarithmic; Derivatives of order two; Rolle's and Lagrange's mean value theorems {a}
12|maths|Applications of Derivatives|Rate of change of quantities; Tangents and normals; Increasing and decreasing functions; Maxima and minima
12|maths|Indefinite Integration|Standard integrals; Integration by substitution; Integration by parts; Partial fractions; Integrals using trigonometric identities
12|maths|Definite Integration|Fundamental theorem of calculus; Properties of definite integrals; Evaluation of definite integrals; Definite integral as limit of a sum {a}
12|maths|Area Under Curves|Area bounded by a curve and an axis; Area between two curves
12|maths|Differential Equations|Order, degree and formation; Variable separable method; Homogeneous equations; Linear first-order equations
12|maths|Vector Algebra|Vectors, addition and components; Dot product; Cross product; Scalar and vector triple products {a}
12|maths|Three Dimensional Geometry|Direction cosines and direction ratios; Straight lines in space; Angle between lines; Skew lines and shortest distance; Equation of a plane {a}; Distance of a point from a plane {a}; Angle between planes, line and plane, coplanar lines {a}
12|maths|Probability (Conditional and Distributions)|Conditional probability and independence; Total probability and Bayes' theorem; Random variables, mean and variance; Binomial distribution
"""

_TAG = re.compile(r"\s*\{([am])\}\s*$")
_EXAM = {"a": "adv", "m": "main", None: "both"}


def _slug(text, limit):
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:limit].strip("-")


def _split_tag(text):
    m = _TAG.search(text)
    return (text[:m.start()].strip(), m.group(1)) if m else (text.strip(), None)


def _build():
    chapters, topics, tree = {}, {}, {g: {s: [] for s in SUBJECTS} for g in GRADES}
    for line in _RAW.strip().splitlines():
        grade, subject, chapter, topic_text = [p.strip() for p in line.split("|", 3)]
        assert grade in GRADES and subject in SUBJECTS, line
        chapter, chapter_tag = _split_tag(chapter)
        cid = "%s%s-%s" % (grade, subject[0], _slug(chapter, 32))
        assert cid not in chapters, "duplicate chapter id " + cid
        entry = {"id": cid, "name": chapter, "grade": grade, "subject": subject, "topics": []}
        for raw in topic_text.split(";"):
            name, tag = _split_tag(raw)
            if not name:
                continue
            tag = tag or chapter_tag
            custom = None
            if " =" in name:                                  # explicit id part, see the top of this file
                name, custom = [x.strip() for x in name.rsplit(" =", 1)]
            tid = "%s-%s" % (cid, _slug(custom or name, 36))
            assert tid not in topics, "duplicate topic id " + tid
            topic = {"id": tid, "name": name, "exam": _EXAM[tag]}
            topics[tid] = dict(topic, chapter=cid, subject=subject, grade=grade)
            entry["topics"].append(topic)
        exams = {t["exam"] for t in entry["topics"]}
        entry["exam"] = exams.pop() if len(exams) == 1 else "both"      # a chapter is "main"/"adv" only if ALL its topics are
        chapters[cid] = entry
        tree[grade][subject].append(entry)
    return chapters, topics, tree


CHAPTERS, TOPICS, _TREE = _build()


def tree_json():
    """The whole syllabus as the page needs it: JEE -> class -> subject -> chapters -> topics."""
    return {"classes": [{"id": g, "name": "Class " + g,
                         "subjects": [{"id": s, "name": SUBJECT_NAMES[s], "chapters": _TREE[g][s]} for s in SUBJECTS]}
                        for g in GRADES]}


SYLLABUS_JSON = tree_json()                                # built once at start-up, it never changes while the app runs


# ---------------------------------------------------------------- links (decoration only)
# Faint "related topic" lines drawn behind the Skill Tree. They never touch unlocking, saving or the strand wiring.
# Two kinds:
#   related = a hand-picked pair of topics from DIFFERENT chapters that really help each other in JEE
#   next    = the last topic of a chapter -> the first topic of the next chapter (same class and subject)
# Each related line below is:  chapter-id/start-of-topic-id | chapter-id/start-of-topic-id | short reason
# The part after the / only has to be the START of the topic's id, and it must match exactly one topic.
_RELATED = """
12m-vector-algebra/vectors-addition | 11p-motion-in-a-plane/vectors | Same vector maths
12m-vector-algebra/cross-product | 11p-rotational-motion/torque | Torque is a cross product
12m-vector-algebra/dot-product | 11p-work-energy-and-power/work-by | Work is a dot product
12m-definite-integration/evaluation | 11p-work-energy-and-power/work-by | Work by a changing force is an integral
12m-applications-of-derivatives/rate-of-change | 11p-motion-in-a-straight-line/position | Velocity and acceleration are derivatives
11m-parabola/standard | 11p-motion-in-a-plane/projectile | Projectile path is a parabola
12m-differential-equations/variable | 12c-chemical-kinetics/integrated | Rate laws are solved by separating variables
12m-differential-equations/variable | 11p-thermal-properties-of-matter/newton | Cooling law is a separable equation
12m-differential-equations/linear | 12p-electromagnetic-induction/rc | RC and LR growth are linear equations
12m-differential-equations/variable | 12p-nuclei/radioactivity | Decay law: dN/dt = -kN
11m-trigonometric-functions/ratios | 11p-oscillations/shm | SHM is a sine or cosine
11m-limits/limit-of-a | 12m-continuity-and-differentiability/continuity | Continuity is defined with limits
11m-limits/limit-of-a | 12m-definite-integration/definite-integral-as | Integral as a limit of a sum
11m-binomial-theorem/binomial-theorem-for | 12m-probability-conditional-and-dist/binomial | Same nCr coefficients
11m-probability-basics/probability-using | 11m-permutations-and-combinations/combinations | Counting favourable cases
12m-matrices/inverse | 12m-determinants/minors | Inverse uses the adjoint
11m-straight-lines/distance-of-a | 12m-three-dimensional-geometry/distance-of-a | Same idea in 2D and 3D
12m-three-dimensional-geometry/angle-between-lines | 12m-vector-algebra/dot | Angle comes from the dot product
11m-quadratic-equations/roots-and | 11c-ionic-equilibrium/ionisation | Weak acid ionisation gives a quadratic
11m-logarithms/definition | 11c-ionic-equilibrium/ph | pH is a logarithm
12m-inverse-trigonometric-functions/principal | 11m-trigonometric-functions/trigonometric-equations | Principal vs general solutions
11m-sequences-and-series/am-gm | 12m-applications-of-derivatives/maxima | Optimise without calculus
11m-parabola/tangent | 12m-applications-of-derivatives/tangents | Tangent slope is the derivative
11m-ellipse/standard | 11p-gravitation/kepler | Planet orbits are ellipses
11p-work-energy-and-power/spring | 11p-oscillations/energy | Spring energy inside SHM
12p-electric-charges-and-fields/charge | 11p-gravitation/universal | Both are inverse-square laws
11p-gravitation/gravitational-field | 12p-electrostatic-potential-and-capa/electric-potential | Field and potential, same idea
11p-gravitation/escape | 11p-work-energy-and-power/conservation | Escape speed from energy conservation
11p-rotational-motion/conservation | 11p-gravitation/kepler | Kepler's 2nd law is angular momentum
11p-rotational-motion/rolling | 11p-laws-of-motion/friction | Rolling needs static friction
11p-mechanical-properties-of-fluids/equation | 11p-work-energy-and-power/conservation | Bernoulli is energy conservation
11p-thermodynamics/first-law | 11c-chemical-thermodynamics/system | The same first law
11p-kinetic-theory-of-gases/ideal | 11c-states-of-matter-gases-and-liqui/gas-laws | The same ideal gas equation
11p-thermodynamics/second-law | 11c-chemical-thermodynamics/entropy | Entropy and the second law
11p-waves/superposition | 12p-wave-optics/young | Interference is superposition
11p-oscillations/damped | 12p-alternating-current/lcr | Resonance in LCR and forced SHM
11p-oscillations/shm | 12p-electromagnetic-induction/rc | LC circuits oscillate like SHM
12p-current-electricity/current | 12c-electrochemistry/conductance | Ohm's law and conductance
12c-electrochemistry/batteries | 12p-current-electricity/cells | Cell emf and internal resistance
12p-electromagnetic-induction/motional | 12p-moving-charges-and-magnetism/force-on-a-moving | Motional emf is the magnetic force
12p-electrostatic-potential-and-capa/potential-energy | 11p-work-energy-and-power/potential | Same potential energy idea
12p-moving-charges-and-magnetism/force-on-a-moving | 11p-motion-in-a-plane/uniform | A charge in B moves in a circle
12p-moving-charges-and-magnetism/torque | 11p-rotational-motion/torque | Torque on a loop
12p-electric-charges-and-fields/electric-dipole | 12p-magnetism-and-matter/bar | Same dipole ideas
12p-ray-optics/refraction | 12p-wave-optics/huygens | Snell's law from Huygens' principle
12p-dual-nature-of-radiation-and-mat/de-broglie | 11c-structure-of-atom/dual | The same de Broglie idea
12p-atoms/bohr | 11c-structure-of-atom/early | The same Bohr model
12p-nuclei/half-life | 12c-chemical-kinetics/integrated | First-order decay and half-life
12p-atoms/characteristic | 11c-classification-of-elements-and-p/modern | Moseley's law gave atomic number
12p-experimental-skills-electricity/metre-bridge | 12p-current-electricity/wheatstone | Metre bridge uses Wheatstone
11p-experimental-skills-mechanics-an/speed-of-sound | 11p-waves/standing | Resonance tube uses standing waves
11c-some-basic-concepts-of-chemistry/concentration | 12c-solutions/concentration | Same concentration terms
11c-chemical-bonding-and-molecular-s/hydrogen | 12c-solutions/raoult | H-bonds cause non-ideal solutions
11c-chemical-equilibrium/gibbs | 12c-electrochemistry/nernst | G, K and cell emf
11c-redox-reactions/oxidation | 12c-electrochemistry/galvanic | Redox drives cells
11c-redox-reactions/redox-titrations | 12c-d-and-f-block-elements/potassium | KMnO4 and K2Cr2O7 titrations
11c-ionic-equilibrium/solubility | 12c-practical-chemistry-and-salt-ana/qualitative-analysis-of-cations | Ksp explains precipitation
11c-chemical-bonding-and-molecular-s/valence | 12c-coordination-compounds/bonding | Hybridisation in complexes
12c-d-and-f-block-elements/oxidation | 12c-coordination-compounds/colour | Colour and magnetism from d electrons
11c-basic-principles-of-organic-chem/stereo | 12c-coordination-compounds/isomerism | Optical and geometrical isomers
11c-basic-principles-of-organic-chem/reactive | 12c-haloalkanes-and-haloarenes/sn1 | Carbocations in SN1
11c-hydrocarbons/benzene | 12c-alcohols-phenols-and-ethers/phenols | Substitution on the ring
11c-basic-principles-of-organic-chem/acidity | 12c-amines/basicity | Basicity of organic compounds
11c-chemical-thermodynamics/gibbs | 12c-general-principles-of-isolation/thermodynamic | Gibbs energy decides extraction
11c-purification-and-characterisatio/quantitative | 11c-some-basic-concepts-of-chemistry/empirical | Percent composition gives the formula
12c-solutions/colligative | 11c-states-of-matter-gases-and-liqui/liquids | Vapour pressure lowering
12c-chemical-kinetics/catalysis | 12c-surface-chemistry/adsorption | Catalysts work by adsorption
12c-polymers/types | 11c-hydrocarbons/alkenes | Alkenes add to form polymers
12c-alcohols-phenols-and-ethers/ethers | 12c-haloalkanes-and-haloarenes/sn1 | Williamson is an SN2 reaction
12c-haloalkanes-and-haloarenes/grignard | 12c-aldehydes-ketones-and-carboxylic/nucleophilic | Grignard adds to carbonyls
11c-hydrogen/hydrogen-as | 12c-electrochemistry/batteries | Hydrogen fuel cells
11c-chemical-bonding-and-molecular-s/vsepr | 12c-p-block-elements-groups-15-to-18/group-18 | Shapes of xenon compounds
11c-chemical-equilibrium/law | 12c-chemical-kinetics/rate-of | K from forward and back rates
"""


def _ref(text):
    """'chapter-id/start-of-topic-id' -> the full topic id. It must match exactly one topic."""
    cid, _, start = [p.strip() for p in text.partition("/")]
    assert cid in CHAPTERS, "unknown chapter in a link: " + text
    hits = [t["id"] for t in CHAPTERS[cid]["topics"] if t["id"][len(cid) + 1:].startswith(start)]
    assert len(hits) == 1, "link must match exactly one topic: %s -> %s" % (text, hits)
    return hits[0]


def _build_links():
    related = []
    for line in _RELATED.strip().splitlines():
        a, b, why = [p.strip() for p in line.split("|")]
        related.append((_ref(a), _ref(b), why))
    nxt = []
    for g in GRADES:
        for s in SUBJECTS:
            ch = _TREE[g][s]
            for c1, c2 in zip(ch, ch[1:]):
                nxt.append((c1["topics"][-1]["id"], c2["topics"][0]["id"], "Next chapter"))
    return related, nxt


RELATED_LINKS, NEXT_LINKS = _build_links()
LINKS = RELATED_LINKS + NEXT_LINKS                         # (topic_id_a, topic_id_b, short_reason)


def _check_links():
    seen = set()
    for a, b, why in LINKS:
        assert a in TOPICS and b in TOPICS, "link to a missing topic: %s, %s" % (a, b)
        assert TOPICS[a]["chapter"] != TOPICS[b]["chapter"], "link inside one chapter: %s, %s" % (a, b)
        assert (a, b) not in seen and (b, a) not in seen, "duplicate link: %s, %s" % (a, b)
        assert why and len(why) <= 60, "reason missing or too long: " + a
        seen.add((a, b))
    assert 60 <= len(RELATED_LINKS) <= 80, "expected 60 to 80 related links, found %d" % len(RELATED_LINKS)
    chapters_in_groups = sum(len(_TREE[g][s]) for g in GRADES for s in SUBJECTS)
    assert len(NEXT_LINKS) == chapters_in_groups - len(GRADES) * len(SUBJECTS), "wrong number of next links"


_check_links()


def links_json():
    """The links as the page needs them: [{a, b, why, kind}], kind is 'related' or 'next'."""
    return [{"a": a, "b": b, "why": why, "kind": "related" if i < len(RELATED_LINKS) else "next"}
            for i, (a, b, why) in enumerate(LINKS)]

if __name__ == "__main__":                                 # python skill_syllabus.py  prints the counts for the review
    for g in GRADES:
        for s in SUBJECTS:
            ch = _TREE[g][s]
            n = sum(len(c["topics"]) for c in ch)
            print("Class %s %-9s %2d chapters %3d topics" % (g, s, len(ch), n))
    kinds = [t["exam"] for t in TOPICS.values()]
    print("TOTAL %d chapters, %d topics (both %d, main only %d, advanced only %d)" % (
        len(CHAPTERS), len(TOPICS), kinds.count("both"), kinds.count("main"), kinds.count("adv")))
    print("LINKS %d related, %d next, %d in all (checks passed)" % (len(RELATED_LINKS), len(NEXT_LINKS), len(LINKS)))

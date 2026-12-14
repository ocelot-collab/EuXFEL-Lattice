"""Cathode to the I1 dump screen, driven by a setpoints file.

The injector RF comes from ``setpoints/i1d_screen.yaml`` and the quadrupole
settings come from ``../special-optics-files/DX12_I1D.txt``.

Run it from inside ``s2e_scripts/`` -- ``data_dir`` is relative::

    cd s2e_scripts && python s2e_up_to_I1D_screen_volts.py

This is a full tracking run: long, and it writes intermediate .npz beams back
into ../beam_files/.  To check the setpoints *without* tracking, use
``load_setpoints("setpoints/i1d_screen.yaml", "../special-optics-files/DX12_I1D.txt").build()``.

The overlay preserves the six quadrupole settings the legacy loop applied.
The old QI.62.I1 entry has no matching magnet and remains a comment.
"""

import time

import matplotlib.pyplot as plt
from ocelot.cpbd.beam import Twiss
from ocelot.cpbd.io import load_particle_array
from ocelot.gui.accelerator import show_e_beam

from euxfel.section_track import SectionLattice
from euxfel.sections import A1, AH1, I1D, LH
from euxfel.volts import load_setpoints

data_dir = "../beam_files/"

# Physics processes.  These describe the tracking model, not the machine, so
# they stay here and the setpoints file never mentions them.
match_exec = True
smooth_exec = True
wake_exec = True
SC_exec = True
CSR_exec = True
coupler_kick_exec = False

sections = [A1, AH1, LH, I1D]

tws0 = Twiss()
tws0.E = 0.005
tws0.beta_x = 0.2865426867699372
tws0.beta_y = 0.2865426867699381
tws0.alpha_x = -0.8390696483216487
tws0.alpha_y = -0.8390696483216522

start = time.time()

p_array_init = load_particle_array(data_dir + "gun/rf_gun_new.npz", print_params=True)

setpoints = load_setpoints(
    "setpoints/i1d_screen.yaml", "../special-optics-files/DX12_I1D.txt"
)

# Apply before SectionLattice is built: each section calculates its design twiss
# as it is constructed, and apply_matching later transforms the beam onto that.
# This mutates the module-level cells, which is process-global and irreversible
# -- fine for a script that runs once and exits, but it is why setpoints.build()
# exists for everything else.
setpoints.apply_in_place(verbose=True)

section_lat = SectionLattice(sequence=sections, tws0=tws0, data_dir=data_dir)

# Physics processes only.  Magnets and RF are owned by the setpoints above, and
# passing "rho", "v" or "phi" here now raises rather than silently overwriting
# what was applied.
config = {
    A1: {"SC": SC_exec, "smooth": True, "wake": wake_exec},
    AH1: {"match": False, "SC": SC_exec, "wake": wake_exec},
    LH: {"SC": SC_exec, "CSR": False, "wake": wake_exec, "match": match_exec},
}

for name, knob in setpoints.knobs.set_items():
    print(f"{name:9s} {knob}")

show_e_beam(p_array_init)
plt.show()

p_array = section_lat.track_sections(
    sections=sections,
    p_array=p_array_init,
    config=config,
    force_ext_p_array=True,
    coupler_kick=coupler_kick_exec,
)

print(f"\nduration = {time.time() - start}")
show_e_beam(p_array)
plt.show()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# (c) 2023/24 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es

"""Central repository for simulation constants and magic numbers."""

# General Simulation Parameters
SIMULATION_START_TIME_DEFAULT = 0.0
SIMULATION_START_TIME_EXTENDED = -1.0
SIMULATION_END_TIME = 5.0
SIMULATION_POINTS = 3000
SIMULATION_EVENT_TIME = 0.0

# The nominal frequency the base angular frequency Wb of the GFM PCS is given for
PCS_WB_FREQUENCY_HZ = 50.0

# Delay and Time Constants (in seconds)
EMT_DELAY_S = 0.02
SCR_BOUND_DELAY_S = 0.01
OVERDAMPED_MAX_DELAY_S = 0.01
UNDERDAMPED_MIN_DELAY_S = 0.01
UNDERDAMPED_MAX_DELAY_S = 0.01

# Phase jump simulated from the transfer function of the converter
PHASE_JUMP_PLL_TIME_CONSTANT_S = 0.01
PHASE_JUMP_MARGIN_LOW_DELAY_S = 0.01
# The levels, relative to the largest peak, the decay of the peaks is timed at: an octave either
# side of the 5 % of RTE's notebook
PHASE_JUMP_DECAY_LEVELS = (0.025, 0.1)
# The decay is timed on the response simulated until its slowest mode falls to this fraction,
# past the end of the curves if need be, so that it does not depend on where they end
PHASE_JUMP_DECAY_RESIDUE = 1e-5
# ...over this many seconds at most, which only a converter that hardly damps its response needs
PHASE_JUMP_DECAY_MAX_HORIZON_S = 600.0
ANGLE_DAMPING_PER_DAMPING = 0.1656
ANGLE_DAMPING_OFFSET = 2.0022

# Limits and modifiers for SCRJump
SCRJUMP_MODIFY_ENVELOPE_S = 0.03

# Time Tunnel Calculation Parameters
TIME_TUNNEL_START_OFFSET = 0.02
TIME_TUNNEL_EXP_TAU = 0.3

import os

tech_name = "ami06"
num_words = int(os.environ.get("DEPTH", "16"))
word_size = int(os.environ.get("BITS", "8"))
num_banks = 1
num_rw_ports = 1
num_r_ports = num_w_ports = 0
words_per_row = int(os.environ.get("AMI06_WPR", "1"))
use_nix = False
check_lvsdrc = False  # separate Cadence Diva stage
analytical_delay = False
spice_name = "spectre"
process_corners = ["TT"]
temperatures = [27]
supply_voltages = [5.0]
output_name = "OR6_%dx%d" % (num_words, word_size)
if words_per_row == 8:
    output_name += "_LP_M8"
output_path = os.environ.get("AMI06_OUT", "output") + "/" + output_name

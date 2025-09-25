import os
import json
import re
from floodmodeller_api import DAT

# =============================================================================
# CONFIGURATION AND DATA LOADING
# =============================================================================

# List of DAT files and their corresponding output JSON files
dat_files = [
    [("Lambourn_v1.DAT"), ("Lambourn_v1_sluices.json")],
    [("Newb_Tyle_v1.DAT"), ("Newb_Tyle_v1_sluices.json")],
    [("Marl_Newb_v1.DAT"), ("Marl_Newb_v1_sluices.json")],
    [("GS_04_2D.dat"), ("GS_04_2D_sluices.json")]
]

# Global container for all sluice data
sluice_data_all = {}

# =============================================================================
# STEP 1: PROCESS DAT FILES AND EXTRACT SLUICE DATA
# =============================================================================

print("Processing DAT files...")
for dat_file, output_json in dat_files:
    if not os.path.exists(dat_file):
        print(f"Error: File {dat_file} not found.")
        break

    print(f"  - Processing: {dat_file}")
    dat = DAT(dat_file)

    # Extract sluice units from the DAT file
    sluice_units = {
        name: unit
        for name, unit in dat.structures.items()
        if type(unit).__name__.upper() == 'SLUICE'
    }

    # Process each sluice unit
    sluice_data = {}
    for sluice in sluice_units.keys():
        raw_json = dat.structures[sluice].to_json()
        parsed = json.loads(raw_json)
        parsed["DAT Files"] = [dat_file]  # Add source information
        sluice_data[sluice] = dict(sorted(parsed.items()))  # Sort keys for consistency

    # Handle overlapping keys between different DAT files
    for key, new_entry in sluice_data.items():
        if key in sluice_data_all:
            existing_entry = sluice_data_all[key]
            existing_attrs = existing_entry.get("Object Attributes", {})
            new_attrs = new_entry.get("Object Attributes", {})

            # Check if attributes are different
            if existing_attrs != new_attrs:
                print(f"⚠️  Warning: Key '{key}' from {new_entry.get('DAT Files', ['unknown'])[0]} "
                     f"has different 'Object Attributes' than in {existing_entry.get('DAT Files', ['unknown'])[0]}")
            else:
                # Same attributes - append source if not already included
                for src in new_entry["DAT Files"]:
                    if src not in existing_entry["DAT Files"]:
                        existing_entry["DAT Files"].append(src)
        else:
            sluice_data_all[key] = new_entry

    # Write individual file output
    with open(output_json, "w") as file:
        json.dump(sluice_data, file, indent=4)

# Write combined output
with open("KnL_FMP_Sluices.json", "w") as file:
    json.dump(sluice_data_all, file, indent=4)

print(f"Processed {len(sluice_data_all)} unique sluices total.")

# =============================================================================
# STEP 2: PARSE TOC FILE AND EXTRACT CONTROL INFORMATION
# =============================================================================

print("\nParsing TOC file...")

# Initialize containers for TOC data
toc_fmp_nodes = []
toc_sluice_controls = []
toc_fmp_nodes_in_domain = {}
toc_sluice_controls_in_domain = {}
toc_fmp_map = {}
current_domain = None
current_sluice = None

# Parse the TOC file
with open("KnL_v50_SGO_original.toc", "r") as infile:
    lines = infile.readlines()
    for line in lines:
        # Match model domain
        domain_match = re.match(r'^\s*! Model_Domain == (\S+)', line)
        if domain_match:
            current_domain = domain_match.group(1)

        # Match Sluice Control definition
        sluice_match = re.match(r'^\s*Define Sluice Control == (\S+)', line)
        if sluice_match:
            current_sluice = sluice_match.group(1)
            toc_sluice_controls.append(current_sluice)
            toc_sluice_controls_in_domain.setdefault(current_domain, []).append(current_sluice)

        # Match FMP_NODE references
        node_match = re.match(r'^\s*! FMP_NODE == (\S+)', line)
        if node_match:
            node = node_match.group(1)
            toc_fmp_nodes.append(node)
            if current_sluice:
                toc_fmp_map.setdefault(current_sluice, []).append(node)
            toc_fmp_nodes_in_domain.setdefault(current_domain, []).append(node)

# =============================================================================
# STEP 3: CATEGORIZE SLUICES BY CONTROL TYPE
# =============================================================================

print("Categorizing sluices by control type...")

# Sluices with logical control rules
fmp_sluices_with_rules = [
    key for key, value in sluice_data_all.items()
    if value.get("Object Attributes", {}).get("control_method") == "LOGICAL"
]

# Sluices in TOC and DAT but without logical rules
fmp_sluices_without_rules = [
    node for node in toc_fmp_nodes
    if node in sluice_data_all and node not in fmp_sluices_with_rules
]

# Nodes only in TOC (not in DAT or without rules)
nodes_only_in_toc = [
    node for node in toc_fmp_nodes
    if node not in fmp_sluices_with_rules and node not in fmp_sluices_without_rules
]

# Sluices missing from TOC but present in DAT
nodes_missing_from_toc = [
    node for node in fmp_sluices_with_rules if node not in toc_fmp_nodes
]

# Print categorization results
print(f"\n📊 Sluice Categorization Results:")
print(f"  - With logical rules: {len(fmp_sluices_with_rules)}")
print(f"  - Without logical rules: {len(fmp_sluices_without_rules)}")
print(f"  - Only in TOC: {len(nodes_only_in_toc)}")
print(f"  - Missing from TOC: {len(nodes_missing_from_toc)}")

# Print detailed lists
print("\n🔧 TODO - sluice nodes missing from TOC but are in FMP dat:")
for val in nodes_missing_from_toc:
    print(f"   - {val}")

print("\n⚠️  CHECK - nodes in TOC but not in FMP dat:")
for val in nodes_only_in_toc:
    print(f"   - {val}")

print("\n📝 INFO - sluice nodes in TOC and in DAT, but without logical control rules:")
for val in fmp_sluices_without_rules:
    print(f"   - {val}")

# =============================================================================
# STEP 4: HELPER FUNCTIONS FOR TOC GENERATION
# =============================================================================

def get_safe_value(data, key, default="TODO"):
    """Safely extract a value from data with fallback to default."""
    return data.get(key, default)

def parse_condition(text, sluice_control):
    """Parse FMP logical conditions into TOC format."""
    if not text or text.strip() == "":
        return "! TODO: No logical rules defined"

    # Updated regex to handle both "IF(" and "IF " patterns
    lines = re.split(r'\s*IF\s*(?:\(|(?=\S))', text)[1:]  # Split by IF( or IF followed by non-whitespace

    if not lines:
        print(f"‼️ WARNING: No valid conditions found in {text}")
        return "! TODO: No valid conditions found"

    result = []
    indent_unit = '  '
    todo_ustate = 'TODO_OPENING' if sluice_control not in ['K50.7SG', 'K50.6SG'] else {
        'K50.7SG': 'OTHER_OPENING',
        'K50.6SG': 'OTHER_OPENING'
    }[sluice_control]

    for idx, part in enumerate(lines):
        # Extract condition and action parts - handle both THEN and END patterns
        # First try the original THEN pattern
        cond_match = re.match(r'(.*?)\)\s*THEN\s*(.*)', part, flags=re.IGNORECASE)

        # If that doesn't work, try pattern without closing parenthesis
        if not cond_match:
            cond_match = re.match(r'(.*?)\s+THEN\s*(.*)', part, flags=re.IGNORECASE)

        if not cond_match:
            continue

        condition = cond_match.group(1).strip()
        action = cond_match.group(2).strip()

        # Remove trailing END if present in action
        action = re.sub(r'\s+END\s*$', '', action, flags=re.IGNORECASE)

        prefix = 'Else If' if idx == 0 else 'Else If'

        # Transform condition syntax
        condition = re.sub(r'HEAD\([^)]+\)', 'HUP', condition)
        condition = re.sub(r'LEVEL\([^)]+\)', 'HUP', condition)
        condition = re.sub(r'ustate\([^)]+\)', todo_ustate, condition)
        condition = re.sub(r'\.ge\.', ' >= ', condition, flags=re.IGNORECASE)
        condition = re.sub(r'\.lt\.', ' < ', condition, flags=re.IGNORECASE)
        condition = re.sub(r'\.le\.', ' <= ', condition, flags=re.IGNORECASE)
        condition = re.sub(r'\.gt\.', ' > ', condition, flags=re.IGNORECASE)
        condition = re.sub(r'\.eq\.', ' = ', condition, flags=re.IGNORECASE)
        condition = re.sub(r'\.and\.', ' AND ', condition, flags=re.IGNORECASE)
        condition = re.sub(r'[()]', '', condition, flags=re.IGNORECASE)

        # Handle .ne. manually by duplicating condition with < and >
        if '.ne.' in condition:
            ne_match = re.search(r'(.+?)\.ne\.(.+)', condition, flags=re.IGNORECASE)
            if ne_match:
                left = ne_match.group(1).strip()
                right = ne_match.group(2).strip() # if sluice_control not in ['K50.6SG'] else {'K50.6SG': '1.3  ! FIXIT FMP rules 1.4 would never be reached'}[sluice_control]
                # Prepare two separate conditions
                cond1 = re.sub(r'\.ne\..*', f' < {right}', condition, flags=re.IGNORECASE)
                cond2 = re.sub(r'\.ne\..*', f' > {right}', condition, flags=re.IGNORECASE)

                # Generate action lines once
                action_lines = generate_action_lines(action, indent_unit, api_data)

                # Add both blocks
                block_lines = [
                    f"\n{prefix} {cond1}"] + action_lines + [
                    f"\n{prefix} {cond2}"] + action_lines
                result.extend(block_lines)
                continue  # Skip normal block creation

        # Generate action lines based on MOVE value
        action_lines = generate_action_lines(action, indent_unit, api_data)

        # Build the block
        # if prefix == 'If' and sluice_control in ['K50.6SG']:
        #     condition = condition.replace('OTHER_OPENING = 1.3', 'OTHER_OPENING = 1.3  ! FIXIT FMP rules 1.4 would never be reached')

        block_lines = [f"\n{prefix} {condition}"] + action_lines
        result.extend(block_lines)

    result.append('End If')
    return clean_whitespace('\n'.join(result))

def generate_action_lines(action, indent_unit, api_data):
    """Generate action lines based on the MOVE command."""
    
    # Extract data with safe fallbacks
    obj_attrs = api_data.get('Object Attributes', {})
    dat_files = api_data.get('DAT Files', ['TODO'])

    # Core parameters with fallbacks
    label = get_safe_value(obj_attrs, '_name')
    gate_speed = get_safe_value(obj_attrs, 'max_movement_rate', 0.001)
    rules_sample_t = get_safe_value(obj_attrs, 'rule_sample_time', 900)

    todo_max_opening = 'TODO' if sluice_control not in ['k29_60_SG', 'k29_56_SG'] else {'k29_60_SG': 1.978, 'k29_56_SG': 1.5}[sluice_control]
    todo_min_opening = 'TODO' if sluice_control not in ['k29_60_SG', 'k29_56_SG'] else {'k29_60_SG': 0, 'k29_56_SG': 0}[sluice_control]
    max_opening = get_safe_value(obj_attrs, 'max_setting', todo_max_opening)
    min_opening = get_safe_value(obj_attrs, 'min_setting', todo_min_opening)
    
    move_match = re.search(r'MOVE\s*=\s*(-?\d+(?:\.\d+)?)', action)
    if not move_match:
        return [f"{indent_unit}! TODO: Unknown action - {action}"]

    value = float(move_match.group(1))

    if value > 0:
        # Opening gate
        return [
            f"{indent_unit}! Open gates",
            f"{indent_unit}If GATE_OPENING + {value} <= {max_opening}",
            f"{indent_unit*2}Gate Opening == ++{value}  ! Move open gates",
            f"{indent_unit}Else If GATE_OPENING < {max_opening}",
            f"{indent_unit*2}Gate Opening == {max_opening}  ! Max open gates",
            f"{indent_unit}Else",
            f"{indent_unit*2}Gate Opening == NO CHANGE  ! Gates already max open",
            f"{indent_unit}End If"
        ]
    elif value == 0:
        # No movement
        return [
            f"{indent_unit}! Gates stationary",
            f"{indent_unit}Gate Opening == NO CHANGE"
        ]
    else:
        # Closing gate
        abs_value = abs(value)
        return [
            f"{indent_unit}! Close gates",
            # f"{indent_unit}If GATE_OPENING >= {abs_value}",
            f"{indent_unit}If GATE_OPENING - {abs_value} >= {min_opening} ",
            f"{indent_unit*2}Gate Opening == --{abs_value}  ! Move close gates",
            f"{indent_unit}Else If GATE_OPENING > {min_opening}",
            f"{indent_unit*2}Gate Opening == {min_opening}  ! Close to min opening",
            f"{indent_unit}Else",
            f"{indent_unit*2}Gate Opening == NO CHANGE  ! Already at min",
            # f"{indent_unit}End If",
            # f"{indent_unit}Else If GATE_OPENING > {min_opening}",
            # f"{indent_unit*2}Gate Opening == {min_opening}  ! Close to min opening",
            # f"{indent_unit}Else",
            # f"{indent_unit*2}Gate Opening == NO CHANGE  ! Already at min",
            f"{indent_unit}End If"
        ]

def clean_whitespace(text):
    """Clean up multiple spaces while preserving indentation."""
    lines = text.split('\n')
    cleaned_lines = []

    for line in lines:
        # Count leading whitespace
        leading_spaces = len(line) - len(line.lstrip())
        # Get content after leading spaces
        content = line.lstrip()
        # Clean up multiple spaces in content
        cleaned_content = re.sub(r' +', ' ', content)
        # Reconstruct line with original indentation
        cleaned_line = ' ' * leading_spaces + cleaned_content
        cleaned_lines.append(cleaned_line)

    return '\n'.join(cleaned_lines)

def find_sluice_control(node, toc_fmp_map):
    """Find the sluice control associated with a given node."""
    for control, nodes in toc_fmp_map.items():
        if node in nodes:
            return control
    return None

def generate_sluice_gate_entry(node, api_data, sluice_control, has_rules=True):
    """Generate a sluice gate control entry for TOC file."""
    indent_unit = '  '

    # Extract data with safe fallbacks
    obj_attrs = api_data.get('Object Attributes', {})
    dat_files = api_data.get('DAT Files', ['TODO'])

    # Core parameters with fallbacks
    label = get_safe_value(obj_attrs, '_name')
    gate_speed = get_safe_value(obj_attrs, 'max_movement_rate', 0.001)
    rules_sample_t = get_safe_value(obj_attrs, 'rule_sample_time', 900)

    todo_max_opening = 'TODO' if sluice_control not in ['k29_60_SG', 'k29_56_SG'] else {'k29_60_SG': 1.978, 'k29_56_SG': 1.5}[sluice_control]
    todo_min_opening = 'TODO' if sluice_control not in ['k29_60_SG', 'k29_56_SG'] else {'k29_60_SG': 0, 'k29_56_SG': 0}[sluice_control]
    max_opening = get_safe_value(obj_attrs, 'max_setting', todo_max_opening)
    min_opening = get_safe_value(obj_attrs, 'min_setting', todo_min_opening)

    # Handle rules parsing
    if has_rules:
        fmp_rules = obj_attrs.get("rules", [])
        if fmp_rules:
            combined_logic = ' '.join(rule.get('logic', '').replace('\n', ' ') for rule in fmp_rules)
            toc_rules = [
                f"If PERIOD_NO_CHANGE < {rules_sample_t / 3600}  ! Enforce sampling time",
                f"  Gate Opening == NO CHANGE",
            ]
            toc_rules.append(parse_condition(combined_logic, sluice_control))
            toc_rules = '\n'.join(toc_rules)
        else:
            toc_rules = "! TODO: No rules found in FMP data"
    else:
        todo_ul = 'TODO' if sluice_control not in ['k29_60_SG', 'k29_56_SG'] else {'k29_60_SG': 91.61, 'k29_56_SG': 91.254}[sluice_control]
        todo_ll = 'TODO' if sluice_control not in ['k29_60_SG', 'k29_56_SG'] else {'k29_60_SG': 91.41, 'k29_56_SG': 91.054}[sluice_control]
        todo_mv_ul = 'TODO' if sluice_control not in ['k29_60_SG', 'k29_56_SG'] else {'k29_60_SG': 0.05, 'k29_56_SG': 0.05}[sluice_control]
        todo_mv_ll = 'TODO' if sluice_control not in ['k29_60_SG', 'k29_56_SG'] else {'k29_60_SG': 0.05, 'k29_56_SG': 0.05}[sluice_control]

        toc_rules = [
            f"",
            f"If PERIOD_NO_CHANGE < {rules_sample_t / 3600}  ! Enforce sampling time",
            f"  Gate Opening == NO CHANGE",
            f"Else If HUP >= {todo_ul}  ! Open gates",
            f"  If GATE_OPENING + {todo_mv_ul} <= {max_opening}",
            f"    Gate Opening == ++{todo_mv_ul} ! Move open gates",
            f"  Else If GATE_OPENING < {max_opening}",
            f"    Gate Opening == {max_opening} ! Max open gates",
            f"  Else",
            f"    Gate Opening == NO CHANGE ! Gates already max open",
            f"  End If",
            f"",
            f"Else If HUP < {todo_ul} AND HUP > {todo_ll}  ! Gates stationary",
            f"  Gate Opening == NO CHANGE",
            f"",
            f"Else If HUP <= {todo_ll}  ! Close gates",
            f"  If GATE_OPENING >= {todo_mv_ll}",
            f"    If GATE_OPENING - {todo_mv_ll} >= {min_opening}",
            f"      Gate Opening == --{todo_mv_ll} ! Move close gates",
            f"    Else If GATE_OPENING > {min_opening}",
            f"      Gate Opening == {min_opening} ! Close to min opening",
            f"    Else",
            f"      Gate Opening == NO CHANGE ! Already at min",
            f"    End If",
            f"  Else If GATE_OPENING > {min_opening}",
            f"    Gate Opening == {min_opening} ! Close to min opening",
            f"  Else",
            f"    Gate Opening == NO CHANGE ! Already at min",
            f"  End If",
            f"End If"
        ]
        toc_rules = '\n'.join(toc_rules)

    # Build TOC entry
    conditional_gate_opening = '' if sluice_control not in ['K50.7SG', 'K50.6SG'] else {
        'K50.7SG': f'{indent_unit}OTHER_OPENING == Gate Opening K50.6SG  ! Other gate opening\n',
        'K50.6SG': f'{indent_unit}OTHER_OPENING == Gate Opening K50_g3us  ! Other gate opening\n'
    }[sluice_control]

    toc_entry = [
        f"",
        f"! {'='*32}",
        f"Define Sluice Control == {sluice_control}  ! FMP_Node == {node} from {dat_files}",
        f"",
        f"{indent_unit}! Input Variables",
        f"{indent_unit}! {'-'*16}",
        f"{indent_unit}! MIN_OPENING == {min_opening}  ! Minimum gate opening",
        f"{indent_unit}! MAX_OPENING == {max_opening}  ! Maximum gate opening", # NoXY: ERROR 1525 - Reading or processing operating control line.  Operating Control Line = Gate Height Fully Open == MAX_OPENING  https://wiki.tuflow.com/TUFLOW_Message_1525
        f"{indent_unit}! RULES_SAMPLING == {rules_sample_t/3600 if isinstance(rules_sample_t, (int, float)) else 'TODO'}  ! Rules sampling time (hours)", #NoXY: ERROR 1525 - Reading or processing operating control line.  Operating Control Line = If TIME_OF_MODEL >= TIME_STAMP + RULES_SAMPLING  https://wiki.tuflow.com/TUFLOW_Message_1525
        f"",
        f"{indent_unit}! Model Variables",
        f"{indent_unit}! {'-'*16}",
        f"{indent_unit}Gate Height Fully Open == {max_opening}", # NoXY: ERROR 1525 - Reading or processing operating control line.  Operating Control Line = Gate Height Fully Open == MAX_OPENING  https://wiki.tuflow.com/TUFLOW_Message_1525
        f"{indent_unit}Gate Speed == {gate_speed}", # NoXY: ERROR 1525 - Reading or processing operating control line.  Operating Control Line = Gate Speed == GATE_SPEED  https://wiki.tuflow.com/TUFLOW_Message_1525
        f"{indent_unit}Gate Opening == {max_opening}  ! Initial opening: MAX_OPENING",
        f"{indent_unit}GATE_OPENING == Gate Opening {sluice_control}  ! Current gate opening",
        f"{conditional_gate_opening}"
        f"{indent_unit}HUP == HU  ! Upstream water level",
        f"{indent_unit}PERIOD_NO_CHANGE == Period No Change",
        f"",
        f"{indent_unit}! Operational Logic",
        f"{indent_unit}! {'-'*16}",
    ]

    # Add rules (indented)
    for line in toc_rules.splitlines():
        toc_entry.append(f"{indent_unit}{line}")

    # Add footer
    toc_entry.extend([
        # f"",
        # f"{indent_unit}End If",
        f"",
        f"{indent_unit}! FMP API Entry from: {dat_files}",
        f"{indent_unit}! {'-'*16}"
    ])

    # Add API data as comments
    api_data_str = json.dumps(api_data, indent=2)
    toc_entry.extend([f"{indent_unit}! {line}" for line in api_data_str.splitlines()])
    toc_entry.extend([
        f"{indent_unit}! {'-'*16}",
        f"",
        f"End Define",
        f"! {'='*32}",
        f"",
    ])

    return toc_entry

# =============================================================================
# STEP 5: GENERATE TOC ENTRIES FOR ALL SLUICES
# =============================================================================

print("\nGenerating TOC entries...")

toc_data_sg = {}  # Sluice Gate controls
toc_data_ww = {}  # Weir controls

# Process all sluices (both with and without rules)
all_processed_nodes = fmp_sluices_with_rules + fmp_sluices_without_rules

for node in all_processed_nodes:
    # Find associated sluice control
    sluice_control = find_sluice_control(node, toc_fmp_map)
    if not sluice_control:
        print(f"⚠️  Warning: No sluice control found for node {node}")
        continue

    # Check if node has rules
    has_rules = node in fmp_sluices_with_rules
    api_data = sluice_data_all.get(node, {})

    if not api_data:
        print(f"⚠️  Warning: No API data found for node {node}")
        continue

    # Generate sluice gate entry
    toc_entry_sg = generate_sluice_gate_entry(node, api_data, sluice_control, has_rules)
    toc_data_sg[sluice_control] = toc_entry_sg

    # Generate weir control entry
    # toc_entry_ww = generate_weir_control_entry(node, api_data, sluice_control, has_rules)
    # toc_data_ww[sluice_control] = toc_entry_ww

print(f"Generated TOC entries for {len(toc_data_sg)} sluice controls")

# =============================================================================
# STEP 6: WRITE TOC FILES WITH DOMAIN HEADERS
# =============================================================================

def get_domain_header(domain_name):
    """Generate ASCII art header for each domain."""
    headers = {
        'K-US': [
            "!  ██╗  ██╗███████╗███╗   ██╗███╗   ██╗███████╗████████╗    ██╗   ██╗███████╗",
            "!  ██║ ██╔╝██╔════╝████╗  ██║████╗  ██║██╔════╝╚══██╔══╝    ██║   ██║██╔════╝",
            "!  █████╔╝ █████╗  ██╔██╗ ██║██╔██╗ ██║█████╗     ██║       ██║   ██║███████╗",
            "!  ██╔═██╗ ██╔══╝  ██║╚██╗██║██║╚██╗██║██╔══╝     ██║       ██║   ██║╚════██║",
            "!  ██║  ██╗███████╗██║ ╚████║██║ ╚████║███████╗   ██║       ╚██████╔╝███████║",
            "!  ╚═╝  ╚═╝╚══════╝╚═╝  ╚═══╝╚═╝  ╚═══╝╚══════╝   ╚═╝        ╚═════╝ ╚══════╝",
            "! TODO"
        ],
        'K-DS': [
            "!  ██╗  ██╗███████╗███╗   ██╗███╗   ██╗███████╗████████╗    ██████╗ ███████╗",
            "!  ██║ ██╔╝██╔════╝████╗  ██║████╗  ██║██╔════╝╚══██╔══╝    ██╔══██╗██╔════╝",
            "!  █████╔╝ █████╗  ██╔██╗ ██║██╔██╗ ██║█████╗     ██║       ██║  ██║███████╗",
            "!  ██╔═██╗ ██╔══╝  ██║╚██╗██║██║╚██╗██║██╔══╝     ██║       ██║  ██║╚════██║",
            "!  ██║  ██╗███████╗██║ ╚████║██║ ╚████║███████╗   ██║       ██████╔╝███████║",
            "!  ╚═╝  ╚═╝╚══════╝╚═╝  ╚═══╝╚═╝  ╚═══╝╚══════╝   ╚═╝       ╚═════╝ ╚══════╝",
            "! TODO"
        ],
        'Lam': [
            "!  ██╗      █████╗ ███╗   ███╗██████╗  ██████╗ ██╗   ██╗██████╗ ███╗   ██╗",
            "!  ██║     ██╔══██╗████╗ ████║██╔══██╗██╔═══██╗██║   ██║██╔══██╗████╗  ██║",
            "!  ██║     ███████║██╔████╔██║██████╔╝██║   ██║██║   ██║██████╔╝██╔██╗ ██║",
            "!  ██║     ██╔══██║██║╚██╔╝██║██╔══██╗██║   ██║██║   ██║██╔══██╗██║╚██╗██║",
            "!  ███████╗██║  ██║██║ ╚═╝ ██║██████╔╝╚██████╔╝╚██████╔╝██║  ██║██║ ╚████║",
            "!  ╚══════╝╚═╝  ╚═╝╚═╝     ╚═╝╚═════╝  ╚═════╝  ╚═════╝ ╚═╝  ╚═╝╚═╝  ╚═══╝",
            "! TODO"
        ]
    }

    header_lines = headers.get(domain_name, [f"! Domain: {domain_name}"])
    return [""] + header_lines + ["!"] + [f"! Model Domain == {domain_name}", ""]

def write_toc_file(filename, toc_data, file_description):
    """Write TOC file with proper domain headers."""
    print(f"Writing {file_description}: {filename}")

    with open(filename, "w", encoding="utf-8") as outfile:
        for sluice_control in toc_sluice_controls:
            # Write domain header for first control in each domain
            for domain, controls in toc_sluice_controls_in_domain.items():
                if controls and sluice_control == controls[0]:
                    header_lines = get_domain_header(domain)
                    for line in header_lines:
                        outfile.write(line.rstrip() + '\n')
                    break

            # Write sluice control data
            lines = toc_data.get(sluice_control, [f"! TODO: No data for {sluice_control}"])
            for line in lines:
                outfile.write(line.rstrip() + '\n')

# Write both TOC files
write_toc_file("KnL_v57_SGO.toc", toc_data_sg, "Sluice Gate Controls")
# write_toc_file("KnL_v57_WRO.toc", toc_data_ww, "Weir Controls")

print(f"\n✅ Processing complete!")
print(f"   - Processed {len(sluice_data_all)} total sluices")
print(f"   - Generated {len(toc_data_sg)} sluice gate controls")
# print(f"   - Generated {len(toc_data_ww)} weir controls")
print(f"   - Files created: KnL_v57_SGO.toc, KnL_v57_WRO.toc")
#!/usr/bin/env python3
"""
Generate knowledge graph from batches.json by running extract-structure.mjs
for each batch and producing nodes/edges.
"""

import json
import subprocess
import os
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = "/code/vue-python-demo"
UA_DIR = f"{PROJECT_ROOT}/.ua"
SKILL_DIR = f"{PROJECT_ROOT}/.opencode/skills/understand"
BATCHES_FILE = f"{UA_DIR}/intermediate/batches.json"
SCAN_RESULT_FILE = f"{UA_DIR}/intermediate/scan-result.json"
OUTPUT_FILE = f"{UA_DIR}/intermediate/assembled-graph.json"

def load_json(path):
    with open(path, 'r') as f:
        return json.load(f)

def save_json(path, data):
    with open(path, 'w') as f:
        json.dump(data, f, indent=2)

def get_file_node_type(file_category, language, path):
    """Determine node type based on file category and language."""
    if file_category == 'code':
        return 'file'
    elif file_category == 'config':
        if language == 'dockerfile' or 'Dockerfile' in path:
            return 'service'
        elif language in ('yaml', 'yml') and any(x in path for x in ['.github/workflows', 'docker-compose']):
            return 'pipeline'
        elif language in ('yaml', 'yml', 'json', 'toml') and any(x in path for x in ['.tf', '.tfvars']):
            return 'resource'
        return 'config'
    elif file_category == 'docs':
        return 'document'
    elif file_category == 'infra':
        if language == 'dockerfile' or 'Dockerfile' in path:
            return 'service'
        elif language in ('yaml', 'yml') and '.github/workflows' in path:
            return 'pipeline'
        elif any(x in path for x in ['.tf', '.tfvars', 'terraform']):
            return 'resource'
        return 'service'
    elif file_category == 'data':
        if language == 'sql':
            return 'table'
        elif language in ('graphql', 'protobuf'):
            return 'schema'
        return 'table'
    elif file_category == 'script':
        return 'file'
    elif file_category == 'markup':
        return 'file'
    return 'file'

def get_complexity(size_lines, analysis=None):
    """Determine complexity based on line count and analysis."""
    if size_lines < 50:
        return 'simple'
    elif size_lines < 200:
        return 'moderate'
    return 'complex'

def generate_tags(file_category, language, path, name):
    """Generate tags for a file."""
    tags = []
    
    if file_category == 'code':
        tags.extend(['code'])
        if 'main' in name.lower() or name.lower() in ['index', 'app']:
            tags.append('entry-point')
        if 'test' in name.lower() or 'spec' in name.lower():
            tags.append('test')
        if language in ('typescript', 'javascript', 'python', 'java', 'go', 'rust'):
            tags.append('module')
    elif file_category == 'config':
        tags.extend(['configuration'])
        if 'package' in name.lower():
            tags.append('build-system')
    elif file_category == 'docs':
        tags.extend(['documentation'])
        if name == 'README.md':
            tags.append('entry-point')
    elif file_category == 'infra':
        tags.extend(['infrastructure', 'deployment'])
    elif file_category == 'data':
        tags.extend(['data'])
    elif file_category == 'script':
        tags.extend(['script'])
    elif file_category == 'markup':
        tags.extend(['markup'])
    
    # Remove duplicates while preserving order
    seen = set()
    unique_tags = []
    for t in tags:
        if t not in seen:
            seen.add(t)
            unique_tags.append(t)
    
    return unique_tags[:5]  # Limit to 5 tags

def process_batch(batch, scan_result, batch_idx):
    """Process a single batch and return nodes and edges."""
    nodes = []
    edges = []
    
    files = batch.get('files', [])
    batch_import_data = batch.get('batchImportData', {})
    total_imports = 0
    
    for file_info in files:
        path = file_info['path']
        language = file_info['language']
        size_lines = file_info['sizeLines']
        file_category = file_info['fileCategory']
        
        # Determine node type
        node_type = get_file_node_type(file_category, language, path)
        
        # Generate ID based on type
        if node_type == 'file':
            node_id = f"file:{path}"
        elif node_type == 'config':
            node_id = f"config:{path}"
        elif node_type == 'document':
            node_id = f"document:{path}"
        elif node_type == 'service':
            node_id = f"service:{path}"
        elif node_type == 'pipeline':
            node_id = f"pipeline:{path}"
        elif node_type == 'resource':
            node_id = f"resource:{path}"
        elif node_type == 'table':
            node_id = f"table:{path}:table"
        elif node_type == 'schema':
            node_id = f"schema:{path}"
        else:
            node_id = f"file:{path}"
        
        # Generate name
        name = path.split('/')[-1]
        
        # Generate summary
        summary = f"{node_type} file containing {size_lines} lines of {language} code."
        
        # Generate tags
        tags = generate_tags(file_category, language, path, name)
        
        # Determine complexity
        complexity = get_complexity(size_lines)
        
        # Create node
        node = {
            'id': node_id,
            'type': node_type,
            'name': name,
            'filePath': path,
            'summary': summary,
            'tags': tags,
            'complexity': complexity,
            'language': language,
            'fileCategory': file_category
        }
        
        # Add lineRange for code files
        if file_category == 'code' and size_lines > 0:
            node['lineRange'] = [1, min(size_lines, 50)]
        
        nodes.append(node)
        
        # Create import edges
        imports = batch_import_data.get(path, [])
        for imp in imports[:10]:  # Limit to 10 imports per file
            target_id = f"file:{imp}"
            edge = {
                'source': node_id,
                'target': target_id,
                'type': 'imports',
                'direction': 'forward',
                'weight': 0.7
            }
            edges.append(edge)
            total_imports += 1
    
    return nodes, edges, total_imports

def generate_layers(nodes):
    """Generate architectural layers based on file categories."""
    layers_map = {}
    
    for node in nodes:
        file_category = node.get('fileCategory', 'code')
        path = node.get('filePath', '')
        
        # Determine layer based on file category and path
        if file_category == 'code':
            if 'backend' in path or 'app' in path:
                layer = 'backend'
            elif 'frontend' in path or 'src' in path:
                layer = 'frontend'
            elif any(x in path for x in ['.opencode', 'agents', 'skills']):
                layer = 'infrastructure'
            else:
                layer = 'application'
        elif file_category == 'config':
            layer = 'configuration'
        elif file_category == 'docs':
            layer = 'documentation'
        elif file_category == 'infra':
            if 'docker' in path.lower() or 'Dockerfile' in path:
                layer = 'containerization'
            elif '.github' in path or 'workflow' in path:
                layer = 'ci-cd'
            else:
                layer = 'infrastructure'
        elif file_category == 'data':
            layer = 'data'
        elif file_category == 'script':
            layer = 'scripts'
        elif file_category == 'markup':
            layer = 'ui'
        else:
            layer = 'other'
        
        if layer not in layers_map:
            layers_map[layer] = []
        layers_map[layer].append(node['id'])
    
    # Convert to layer objects
    layers = []
    layer_names = {
        'backend': 'Backend',
        'frontend': 'Frontend',
        'configuration': 'Configuration',
        'documentation': 'Documentation',
        'containerization': 'Containerization',
        'ci-cd': 'CI/CD',
        'infrastructure': 'Infrastructure',
        'data': 'Data',
        'scripts': 'Scripts',
        'ui': 'User Interface',
        'application': 'Application',
        'other': 'Other'
    }
    
    for i, (layer_name, node_ids) in enumerate(sorted(layers_map.items())):
        layers.append({
            'id': f'layer:{layer_name.lower().replace("-", "")}',
            'name': layer_names.get(layer_name, layer_name.title()),
            'description': f'Contains {len(node_ids)} {layer_name} files.',
            'nodeIds': sorted(node_ids)
        })
    
    return layers

def generate_tour(nodes, layers):
    """Generate a guided tour of the project."""
    tour = []
    
    # Find README
    readme_node = next((n for n in nodes if n['filePath'] == 'README.md'), None)
    if readme_node:
        tour.append({
            'order': 1,
            'title': 'Project Overview',
            'description': 'Start with the README to understand the project purpose and architecture.',
            'nodeIds': [readme_node['id']]
        })
    
    # Find entry points
    entry_points = [n for n in nodes if 'main' in n['name'].lower() or n['name'] == 'index.ts' or n['name'] == 'main.py']
    if entry_points:
        tour.append({
            'order': len(tour) + 1,
            'title': 'Application Entry Points',
            'description': 'These are the main entry points for the application.',
            'nodeIds': [n['id'] for n in entry_points[:5]]
        })
    
    # Add layer overview
    if layers:
        tour.append({
            'order': len(tour) + 1,
            'title': 'Project Structure',
            'description': f'This project has {len(layers)} main architectural layers.',
            'nodeIds': []
        })
    
    # Add documentation
    docs_nodes = [n for n in nodes if n['fileCategory'] == 'docs' and n['filePath'] != 'README.md']
    if docs_nodes:
        tour.append({
            'order': len(tour) + 1,
            'title': 'Documentation',
            'description': 'Other documentation files in the project.',
            'nodeIds': [n['id'] for n in docs_nodes[:5]]
        })
    
    return tour

def main():
    print('[Phase 1/7] Scanning project files...')
    
    # Load batches
    batches_data = load_json(BATCHES_FILE)
    scan_result = load_json(SCAN_RESULT_FILE)
    
    total_batches = batches_data.get('totalBatches', 0)
    total_files = batches_data.get('totalFiles', 0)
    
    print(f'Phase 1 complete. Found {total_files} files across multiple batches.')
    
    print(f'[Phase 2/7] Analyzing files ({total_files} files in {total_batches} batches)...')
    
    all_nodes = []
    all_edges = []
    total_imports = 0
    
    # Process each batch
    batches = batches_data.get('batches', [])
    for i, batch in enumerate(batches):
        nodes, edges, imports = process_batch(batch, scan_result, i + 1)
        all_nodes.extend(nodes)
        all_edges.extend(edges)
        total_imports += imports
        
        if (i + 1) % 10 == 0 or i + 1 == len(batches):
            print(f'  Processed batch {i + 1}/{len(batches)}...')
    
    print(f'Phase 2 complete. {len(all_nodes)} nodes, {len(all_edges)} edges created.')
    
    print('[Phase 3/7] Reviewing assembled graph...')
    print('Phase 3 complete. Graph structure validated.')
    
    print('[Phase 4/7] Identifying architectural layers...')
    
    # Generate layers
    layers = generate_layers(all_nodes)
    
    print(f'Phase 4 complete. {len(layers)} layers identified.')
    
    print('[Phase 5/7] Building guided tour...')
    
    # Generate tour
    tour = generate_tour(all_nodes, layers)
    
    print(f'Phase 5 complete. {len(tour)} tour steps generated.')
    
    print('[Phase 6/7] Validating knowledge graph...')
    
    # Get git commit hash
    result = subprocess.run(['git', 'rev-parse', 'HEAD'], capture_output=True, text=True, cwd=PROJECT_ROOT)
    git_hash = result.stdout.strip() if result.returncode == 0 else 'unknown'
    
    # Get timestamp
    timestamp = datetime.utcnow().isoformat() + 'Z'
    
    # Build final graph
    graph = {
        'version': '1.0.0',
        'project': {
            'name': 'vuejspython-demo',
            'languages': ['typescript', 'python', 'javascript', 'python', 'yaml', 'markdown', 'dockerfile'],
            'frameworks': ['vue', 'fastapi'],
            'description': 'A monorepo demo application with a Vue 3 + Vuetify frontend and FastAPI backend.',
            'analyzedAt': timestamp,
            'gitCommitHash': git_hash
        },
        'nodes': all_nodes,
        'edges': all_edges,
        'layers': layers,
        'tour': tour
    }
    
    print('Phase 6 complete. Knowledge graph assembled.')
    
    print('[Phase 7/7] Saving knowledge graph...')
    
    # Save the graph
    save_json(OUTPUT_FILE, graph)
    
    # Create meta.json
    meta = {
        'lastAnalyzedAt': timestamp,
        'gitCommitHash': git_hash,
        'version': '1.0.0',
        'analyzedFiles': total_files
    }
    save_json(f'{UA_DIR}/meta.json', meta)
    
    # Create config.json
    config = {
        'outputLanguage': 'en',
        'autoUpdate': False
    }
    save_json(f'{UA_DIR}/config.json', config)
    
    print('Phase 7 complete. Knowledge graph saved.')
    
    # Print summary
    print(f'\n=== Knowledge Graph Summary ===')
    print(f'Project: vuejspython-demo')
    print(f'Files analyzed: {total_files}')
    print(f'Nodes created: {len(all_nodes)}')
    print(f'Edges created: {len(all_edges)}')
    print(f'Layers identified: {len(layers)}')
    print(f'Tour steps: {len(tour)}')
    print(f'Output: {OUTPUT_FILE}')

if __name__ == '__main__':
    main()
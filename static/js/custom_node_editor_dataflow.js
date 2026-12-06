document.addEventListener('DOMContentLoaded', function () {
    // Initialize Drawflow
    const container = document.getElementById('drawflow');
    const editor = new Drawflow(container);
    editor.start();

    // Register node types for workflow
    editor.registerNode('start', `
        <div class="start" style="text-align: center;">
            <strong>start</strong><br>
            <span>Begin Workflow</span>
        </div>
    `, {inputs: 0, outputs: 1});

    // editor.registerNode('workstation', `
    //     <div class="workstation" style="text-align: center;">
    //         <strong>Workstation</strong><br>
    //         <input type="text" df-name placeholder="Workstation Name"><br>
    //         <select df-operation>
    //             <option value="assemble">Assemble</option>
    //             <option value="inspect">Inspect</option>
    //             <option value="pack">Pack</option>
    //         </select>
    //     </div>
    // `, {inputs: 2, outputs: 2}); // Multiple inputs/outputs
    editor.registerNode('workstation', `
    <div class="workstation" style="text-align: center;">
        <strong>Workstation</strong><br>
        <input type="text" df-name placeholder="Workstation Name"><br>
        <select df-operation>
            <option value="assemble">Assemble</option>
            <option value="inspect">Inspect</option>
            <option value="pack">Pack</option>
        </select><br>
        <textarea class="litegraph-textarea" df-description placeholder="Enter description..."></textarea>
    </div>
    `, {inputs: 1, outputs: 1});

    editor.registerNode('end', `
        <div class="end" style="text-align: center;">
            <strong>End</strong><br>
            <textarea class="litegraph-textarea" df-description placeholder="Enter process description..."></textarea>
        </div>
    `, {inputs: 2, outputs: 0});


    // Add initial nodes for demo
    editor.addNode('start', 2, 2, 50, 50, 'start', {}, 'start');
    editor.addNode('workstation', 2, 2, 300, 100, 'workstation', {name: 'WS1', operation: 'assemble'}, 'workstation');
    editor.addNode('workstation', 2, 2, 300, 300, 'workstation', {name: 'WS2', operation: 'inspect'}, 'workstation');
    editor.addNode('end', 2, 0, 500, 200, 'end', {description: 'Final process completed.'}, 'end');

    // Add new workstation node
    document.getElementById('addWorkstationBtn').addEventListener('click', function () {
        const nodeType = document.getElementById('nodeTypeSelect').value;
        const nodeCount = Object.keys(editor.export().drawflow.Home.data).length;
        let data, inputs, outputs;
        if (nodeType === 'start') {
            data = {};
            inputs = 0;
            outputs = 1;
        } else if (nodeType === 'workstation') {
            data = { name: `WS${nodeCount + 1}`, operation: 'assemble', description: 'AAAAA' };
            //data = {name: `WS${nodeCount + 1}`, operation: 'assemble'};
            inputs = 1;
            outputs = 1;
        } else if (nodeType === 'end') {
            data = {description: 'Enter process description...'};
            inputs = 2;
            outputs = 0;
        }
        editor.addNode(nodeType, inputs, outputs, 200 + (nodeCount * 50), 200, nodeType, data, nodeType);
        editor.drawflow.draw();
    });

    // RIGHT CLICK MENU
    // const contextMenu = document.getElementById('context-menu');
    // container.addEventListener('contextmenu', (e) => {
    //     e.preventDefault();
    //     contextMenu.style.left = `${e.clientX}px`;
    //     contextMenu.style.top = `${e.clientY}px`;
    //     contextMenu.style.display = 'block';
    // });
    // document.addEventListener('click', () => {
    //     contextMenu.style.display = 'none';
    // });
    // contextMenu.querySelectorAll('.menu-item').forEach(item => {
    //     item.addEventListener('click', () => {
    //         const nodeType = item.dataset.type;
    //         const rect = container.getBoundingClientRect();
    //         const x = parseInt(contextMenu.style.left) - rect.left;
    //         const y = parseInt(contextMenu.style.top) - rect.top;
    //         const nodeCount = Object.keys(editor.export().drawflow.Home.data).length;
    //
    //         let data, inputs, outputs;
    //         if (nodeType === 'start') {
    //             data = {};
    //             inputs = 0;
    //             outputs = 1;
    //         } else if (nodeType === 'workstation') {
    //             data = {name: `WS${nodeCount + 1}`, operation: 'assemble'};
    //             inputs = 2;
    //             outputs = 2;
    //         } else if (nodeType === 'end') {
    //             data = {description: 'Enter process description...'};
    //             inputs = 2;
    //             outputs = 0;
    //         }
    //
    //         editor.addNode(nodeType, inputs, outputs, x, y, nodeType, data, nodeType);
    //         console.log(`Added ${nodeType} node at (${x}, ${y})`);
    //         contextMenu.style.display = 'none';
    //         editor.drawflow.draw();
    //     });
    // });


// Drag-and-drop support
    const draggableNodes = document.querySelectorAll('.draggable-node');
    draggableNodes.forEach(node => {
        node.addEventListener('dragstart', (e) => {
            e.dataTransfer.setData('nodeType', e.target.dataset.type);
        });
    });

    container.addEventListener('dragover', (e) => {
        e.preventDefault();
    });

    container.addEventListener('drop', (e) => {
        e.preventDefault();
        const nodeType = e.dataTransfer.getData('nodeType');
        const rect = container.getBoundingClientRect();
        const x = e.clientX - rect.left;
        const y = e.clientY - rect.top;
        const nodeCount = Object.keys(editor.export().drawflow.Home.data).length;

        let data, inputs, outputs;
        if (nodeType === 'start') {
            data = {};
            inputs = 0;
            outputs = 1;
        } else if (nodeType === 'workstation') {
            data = {name: `WS${nodeCount + 1}`, operation: 'assemble'};
            inputs = 1;
            outputs = 2;
        } else if (nodeType === 'end') {
            data = {description: 'Enter process description...'};
            inputs = 2;
            outputs = 0;
        }

        editor.addNode(nodeType, inputs, outputs, x, y, nodeType, data, nodeType);
        console.log(`Dropped ${nodeType} node at (${x}, ${y})`);
        editor.drawflow.draw();
    });


    // Load initial graph data from Django
    let initialGraphJson;
    try {
        initialGraphJson = JSON.parse(document.getElementById('initial_graph_json').textContent);
        if (initialGraphJson && Object.keys(initialGraphJson).length) {
            editor.import(initialGraphJson);
            console.log('Workflow loaded from Django backend:', initialGraphJson);
        } else {
            console.log('No initial workflow data from Django backend.');
        }
    } catch (e) {
        console.error('Error parsing initial graph JSON:', e);
    }


    // Save workflow
    document.getElementById('saveGraphBtn').addEventListener('click', function () {
        const graphData = editor.export();
        console.log('Saving workflow data:', graphData);
        fetch('/pkiapp/lean/nodesave/', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': getCookie('csrftoken')
            },
            body: JSON.stringify(graphData)
        })
            .then(response => response.json())
            .then(data => {
                console.log('Success:', data);
                alert(data.message);
            })
            .catch(error => {
                console.error('Error:', error);
                alert('Error saving workflow data.');
            });
    });

    // Load workflow
    document.getElementById('loadGraphBtn').addEventListener('click', function () {
        console.log('Load Workflow button clicked!');
        fetch('/pkiapp/lean/nodeview/')
            .then(response => response.json())
            .then(data => {
                if (data.status === 'success' && data.graph_data) {
                    editor.import(data.graph_data);
                    alert('Workflow loaded from backend!');
                } else {
                    alert('Failed to load workflow data: ' + data.message);
                }
            })
            .catch(error => {
                console.error('Error loading workflow:', error);
                alert('Error loading workflow data.');
            });
    });

    // Clear workflow
    document.getElementById('clearGraphBtn').addEventListener('click', function () {
        editor.clear();
        alert('Workflow cleared!');
    });

    // CSRF token helper
    function getCookie(name) {
        let cookieValue = null;
        if (document.cookie && document.cookie !== '') {
            const cookies = document.cookie.split(';');
            for (let i = 0; i < cookies.length; i++) {
                const cookie = cookies[i].trim();
                if (cookie.substring(0, name.length + 1) === (name + '=')) {
                    cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
                    break;
                }
            }
        }
        return cookieValue;
    }

    // Event listeners for debugging
    editor.on('nodeCreated', function (id) {
        console.log('Node created:', id);
    });

    editor.on('connectionCreated', function (connection) {
        console.log('Connection created:', connection);
        // Validate connection (e.g., prevent cycles)
        // Add logic here if needed
    });

    editor.on('nodeDataChanged', function (data) {
        console.log('Node data updated:', data);
    });
});
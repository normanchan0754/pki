document.addEventListener('DOMContentLoaded', function () {
    // Initialize Drawflow
    const container = document.getElementById('drawflow');
    const editor = new Drawflow(container);
    editor.start();

    // Register node types for workflow
    // editor.registerNode('start', {inputs: 1, outputs: 1});
    // editor.registerNode('workstation', {inputs: 1, outputs: 1});
    // editor.registerNode('end', {inputs: 1, outputs: 1});


    // Add initial nodes for demo
    editor.addNode('start', 1, 1, 50, 50, 'start', {}, 'start');
    // editor.addNode('workstation', 1, 2, 300, 100, 'workstation', {name: 'WS1', operation: 'assemble'}, 'workstation1');
    // editor.addNode('workstation', 2, 2, 300, 300, 'workstation', {name: 'WS2', operation: 'inspect'}, 'workstation3');
    // editor.addNode('end', 1, 0, 500, 200, 'end', {description: 'Final process completed.'}, 'end1');

    // Event listeners for drag-and-drop
    const elements = document.getElementsByClassName('drag-drawflow');
    for (let i = 0; i < elements.length; i++) {
        elements[i].addEventListener('touchend', drop, false);
        elements[i].addEventListener('touchmove', positionMobile, false);
        elements[i].addEventListener('touchstart', drag, false);
        elements[i].addEventListener('dragstart', drag, false); // For desktop drag,取得NODE的内容
    }

    container.addEventListener('dragover', allowDrop); // Allow dropping on the drawflow container
    container.addEventListener('drop', drop); // Handle drop on the drawflow container


    let item_selec = '';
    let last_move = null;

    function positionMobile(ev) {
        last_move = ev;
    }

    function allowDrop(ev) {
        ev.preventDefault();
    }

    function drag(ev) {
        if (ev.type === "touchstart") {
            item_selec = ev.target.closest(".drag-drawflow").getAttribute('data-node');
        } else {
            // For desktop, set the dataTransfer
            ev.dataTransfer.setData("nodeType", ev.target.getAttribute('data-node'));
            ev.dataTransfer.setData("nodeText", ev.target.textContent.trim()); // Get the text content of the dragged node
        }
    }

    function drop(ev) {
        if (ev.type === "touchend") {
            const parentdrawflow = document.elementFromPoint(last_move.touches[0].clientX, last_move.touches[0].clientY).closest("#drawflow");
            if (parentdrawflow != null) {
                // For mobile, we don't have nodeText from dataTransfer, so we'll use item_selec as name
                addNodeToDrawFlow(item_selec, item_selec, last_move.touches[0].clientX, last_move.touches[0].clientY);
            }
            item_selec = '';
        } else {
            ev.preventDefault();
            const nodeType = ev.dataTransfer.getData("nodeType");
            const nodeText = ev.dataTransfer.getData("nodeText"); // Get the text content
            addNodeToDrawFlow(nodeType, nodeText, ev.clientX, ev.clientY);
        }
    }

    function addNodeToDrawFlow(nodeType, nodeText, pos_x, pos_y) {
        if (editor.editor_mode === 'fixed') {
            return false;
        }

        // Adjust coordinates for Drawflow's internal canvas
        pos_x = pos_x * (editor.precanvas.clientWidth / (editor.precanvas.clientWidth * editor.zoom)) - (editor.precanvas.getBoundingClientRect().x * (editor.precanvas.clientWidth / (editor.precanvas.clientWidth * editor.zoom)));
        pos_y = pos_y * (editor.precanvas.clientHeight / (editor.precanvas.clientHeight * editor.zoom)) - (editor.precanvas.getBoundingClientRect().y * (editor.precanvas.clientHeight / (editor.precanvas.clientHeight * editor.zoom)));

        let newNodeHtml = '';
        let nodeInputs = 0;
        let nodeOutputs = 0;
        let nodeData = {};
        let nodeClass = nodeType; // Use nodeType for the CSS class

        switch (nodeType) {
            case 'start':
                newNodeHtml = `<div><div class="title-box">Start</div></div>`;
                nodeInputs = 0;
                nodeOutputs = 1;
                nodeData = {}; // No specific data for start beyond the name
                break;
            case 'end':
                newNodeHtml = `<div><div class="title-box">End</div></div>`;
                nodeInputs = 1;
                nodeOutputs = 0;
                nodeData = {description: 'Final process completed.'};
                break;
            case 'workstation': // This will handle dynamic 'workstation' nodes from Excel upload
                newNodeHtml = `<div><div class="title-box">${nodeText}</div></div>`;
                nodeInputs = 1;
                nodeOutputs = 1;
                //nodeData = {name: nodeText, operation: ''}; // Set initial name from dragged text
                nodeData = {name: nodeText,}; // Set initial name from dragged text
                nodeClass = 'workstation'; // Force 'workstation' class for these
                break;
            case 'template': // The "Start" node in your HTML has data-node="template"
                newNodeHtml = `<div><div class="title-box">Start</div></div>`;
/*                newNodeHtml = `
                    <div>
                        <div class="title-box">${nodeText}</div>
                        <div class="box">
                            <input type="text" df-name value="${nodeText}">
                            <textarea df-operation placeholder="Operation details"></textarea>
                        </div>
                    </div>
                `;*/
                nodeInputs = 1;
                nodeOutputs = 1;
                //nodeData = {name: nodeText, operation: ''}; // Set initial name from dragged text
                nodeData = {name: nodeText,}; // Set initial name from dragged text
                nodeClass = 'workstation'; // Force 'workstation' class for these
                break;
            default:
                // Fallback for any other dynamically added nodes if needed
                newNodeHtml = `
                    <div>
                        <div class="title-box">${nodeText}</div>
                        <div class="box">
                            <input type="text" df-name value="${nodeText}">
                        </div>
                    </div>
                `;
                nodeInputs = 1;
                nodeOutputs = 1;
                nodeData = {name: nodeText};
                nodeClass = 'workstation'; // Default to workstation if type is unknown but dragged
                break;
        }

        // Generate a unique ID for the new node
        const nodeId = nodeType + '_' + Date.now();
        editor.addNode(nodeType, nodeInputs, nodeOutputs, pos_x, pos_y, nodeClass, nodeData, newNodeHtml);
    }
// Optional: Handle node movement to debug data issues
    editor.on('nodeMoved', (id) => {
        const node = editor.getNodeFromId(id);
        console.log(`Moved node ${id} with data:`, node.data);
        if (!node.data || typeof node.data !== 'object') {
            console.warn(`Node ${id} has invalid data, resetting to empty object`);
            editor.updateNodeDataFromId(id, {});
        }
    });

// Load workflow
/*    document.getElementById('loadGraphBtn').addEventListener('click', function () {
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
    });*/
// Clear workflow
    document.getElementById('clearGraphBtn').addEventListener('click', function () {
        editor.clear();
        alert('Workflow cleared!');
    });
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
});
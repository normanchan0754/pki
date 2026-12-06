// custom_node_editor.js

document.addEventListener('DOMContentLoaded', function () {
    console.log(LiteGraph.VERSION);
    var graph = new LGraph();
    var canvas = new LGraphCanvas("#mycanvas", graph);
    console.log(LiteGraph.VERSION);

    // 禁用节点左键点击的默认行为 - 此处保持注释状态
    // canvas.onMouse = function (e) {
    //     // 检查是否是左键点击且在节点上
    //     if (e.type === "mousedown" && e.which === 1 && this.EndNode) {
    //         // 如果你不想阻止拖动，可以在这里添加逻辑
    //         // 否则，直接阻止事件传播，或者返回 false
    //         e.stopPropagation();
    //         return false;
    //     }
    //     // 调用原始的 onMouse 方法处理其他情况
    //     LiteGraph.LGraphCanvas.prototype.onMouse.apply(this, arguments);
    // };

    // 注册自定义节点类型
    // Start Node
    function StartNode() {
        this.addOutput("output", "string");
        this.addProperty("PH", "Hello");
        this.addWidget("text", "OP", this.properties.PH, function (v) {
            this.PH.message = v;
        }, {property: "PH"});
        this.color = "#4C7878";
        this.bgcolor = "#335050";
    }

    StartNode.title = "Start";
    StartNode.desc = "Initial node";
    LiteGraph.registerNodeType("start", StartNode);

    // Process Node (Modified for dynamic inputs and robust onExecute)
    function ProcessNode() {
        this.addOutput("output", "string");
        this.addOutput("output2", "string");
        this.addInput("input1", "string"); // Start with one input
        this.addInput("input2", "string"); // Start with one input
        this.properties = {
            numInputs: 2, // Track the number of inputs
            result: "N/A"
        };
        this.addWidget("text", "UI", this.properties.result, null, {property: "result", disabled: true});
        this.color = "#784C78";
        this.bgcolor = "#503350";
        this.size = [200, 100]; // Initial size, adjust as needed
    }

    ProcessNode.title = "Process Data";
    ProcessNode.desc = "Processes data";

    // Method to dynamically add an input port
    ProcessNode.prototype.addDynamicInput = function () {
        this.properties.numInputs++; // Increment the count of inputs
        const newPortName = "input" + this.properties.numInputs;
        this.addInput(newPortName, "string"); // Add a new input port with a generic type
        // Adjust node height to accommodate the new port
        this.size[1] += LiteGraph.NODE_SLOT_HEIGHT;
        this.setDirtyCanvas(true, true); // Force redraw
    };

    // Method to dynamically remove the last input port
    ProcessNode.prototype.removeDynamicInput = function () {
        // Ensure there's at least one input remaining to prevent removing the initial one
        if (this.properties.numInputs > 1) {
            const lastPortIndex = this.inputs.length - 1; // Get the index of the last input
            this.removeInput(lastPortIndex); // Remove the input by its index
            this.properties.numInputs--;
            // Decrease node height
            this.size[1] -= LiteGraph.NODE_SLOT_HEIGHT;
            this.setDirtyCanvas(true, true); // Force redraw
        } else {
            console.warn("Cannot remove the last input port. A ProcessNode must have at least one input.");
        }
    };

    // Override onExecute to handle multiple inputs
    ProcessNode.prototype.onExecute = function () {
        let concatenatedInput = "";
        for (let i = 0; i < this.inputs.length; i++) {
            const inputData = this.getInputData(i);
            if (inputData !== undefined && inputData !== null) {
                concatenatedInput += String(inputData) + (i < this.inputs.length - 1 ? " " : ""); // Concatenate inputs
            }
        }
        this.properties.result = concatenatedInput || "N/A";
        this.widgets[0].value = this.properties.result; // Update UI widget
        this.setOutputData(0, this.properties.result); // Output the result
    };

    LiteGraph.registerNodeType("basic/process", ProcessNode);

    // End Node (Modified for non-editable multi-line text)
    function EndNode() {
        this.addInput("input", "string");
        this.addProperty("result", "ABC");
        this.addWidget("text", "UI", this.properties.result, null, {property: "result", disabled: true});

        // Add a non-editable multi-line text property
        this.addProperty("description", "This is an End Node.\nIt marks the end of a process.\nNo further output.");
        // Adjust node size to accommodate multi-line text
        this.size = [250, 120]; // Example size, adjust as needed

        this.color = "#784C4C";
        this.bgcolor = "#503333";
    }

    EndNode.title = "End";
    EndNode.desc = "Final node";

    // Draw non-editable multi-line text for EndNode
    EndNode.prototype.onDrawForeground = function (ctx, canvas) {
        const text = this.properties.description;
        const lines = text.split('\n');
        const lineHeight = 14; // Per line height
        const startX = 10;
        const startY = 60; // Text start Y coordinate, adjust to avoid title and input ports

        ctx.font = "12px Arial";
        ctx.fillStyle = LiteGraph.WIDGET_TEXT_COLOR; // Use LiteGraph default widget text color

        for (let i = 0; i < lines.length; i++) {
            ctx.fillText(lines[i], startX, startY + i * lineHeight);
        }
    };

    // Override EndNode's onWidget to prevent any associated widget's edit box from popping up.
    EndNode.prototype.onWidget = function (widget, event) {
        // Prevent the "UI" widget's edit box from popping up
        if (widget.name === "UI") {
            return false;
        }
        return true; // Allow other widgets (if any) to behave normally
    };

    // Original onExecute logic for EndNode
    EndNode.prototype.onExecute = function () {
        var input = this.getInputData(0);
        if (input !== undefined) {
            this.properties.result = input;
            this.widgets[0].value = input; // Update UI widget
        }
    };

    LiteGraph.registerNodeType("basic/end", EndNode);

    // -------------------------------------------------------------
    // Global Canvas Right-Click Context Menu (THIS IS THE KEY PART)
    // -------------------------------------------------------------
    canvas.onContextMenu = function (e) {
        // Get the node under the mouse pointer
        const node = this.getNodeOnPos(e.canvasX, e.canvasY);

        if (node) {
            // If right-clicked on a node
            e.preventDefault(); // Prevent default browser context menu

            // Create the context menu
            const menu = new LiteGraph.ContextMenu([
                {
                    content: "Add Input Port",
                    callback: function () {
                        // Check if the clicked node supports dynamic inputs
                        // In this example, only ProcessNode allows adding inputs
                        if (node instanceof ProcessNode) {
                            node.addDynamicInput();
                        } else {
                            console.warn("This node type does not support dynamic inputs.");
                        }
                    }
                },
                {
                    content: "Remove Last Input Port",
                    callback: function () {
                        if (node instanceof ProcessNode) {
                            node.removeDynamicInput();
                        } else {
                            console.warn("This node type does not support dynamic inputs.");
                        }
                    }
                },
                null, // Separator for visual grouping
                {
                    content: "Properties",
                    callback: function () {
                        // Default properties menu
                        node.showProperties();
                    }
                },
                {
                    content: "Remove Node",
                    callback: function () {
                        graph.remove(node); // Remove the node from the graph
                    }
                }
            ], {
                event: e, // Pass the event object to position the menu correctly
                scale: this.ds.scale // Pass current canvas scale for correct scaling of menu
            });

        } else {
            // If right-clicked on the canvas background (no node)
            // Call the original LiteGraph canvas context menu to retain its default functionality
            LiteGraph.LGraphCanvas.prototype.onContextMenu.call(this, e);
        }
    };

    // LiteGraph.js Core Event Listener
    graph.onAfterExecute = function () {
        // This loop updates the 'result' property of EndNodes based on their input
        var nodes = graph.findNodesByType("basic/end");
        nodes.forEach(function (endNode) {
            var inputLink = endNode.getInputData(0); // Get data from the first input port
            if (inputLink !== undefined) {
                endNode.properties.result = inputLink;
                endNode.widgets[0].value = inputLink; // Also update the UI widget for result
                endNode.setDirtyCanvas(true, true); // Force redraw
            }
        });
    };

    // ---------------------- Django Backend Interaction ----------------------

    // Get initial graph data from Django template (assuming 'initial_graph_json' is in your HTML)
    var initialGraphJson = JSON.parse(document.getElementById('initial_graph_json').textContent);
    console.log("Initial graph data loaded from Django backend (if any).");
    if (initialGraphJson) {
        graph.configure(initialGraphJson);
        canvas.draw(true, true); // Redraw canvas after loading graph
        console.log("Graph loaded from Django backend:", initialGraphJson);
    } else {
        console.log("No initial graph data from Django backend.");
    }

    // Load Graph button handler
    document.getElementById('loadGraphBtn').addEventListener('click', function () {
        console.log("Load Graph button clicked!");
        fetch('/lean/nodeview/') // Your Django URL to fetch graph data
            .then(response => response.json())
            .then(data => {
                if (data.status === 'success' && data.graph_data) {
                    graph.configure(data.graph_data);
                    canvas.draw(true, true); // Redraw canvas after loading
                    alert("Graph loaded from backend!");
                } else {
                    alert("Failed to load graph data: " + data.message);
                }
            })
            .catch(error => {
                console.error('Error loading graph:', error);
                alert('Error loading graph data.');
            });
    });

    // Save Graph button handler
    document.getElementById('saveGraphBtn').addEventListener('click', function () {
        var graphData = graph.serialize(); // LiteGraph serializes graph data to JSON
        console.log("Saving graph data:", graphData);

        fetch('/pkiapp/lean/nodesave/', { // Your Django URL to save graph data
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': getCookie('csrftoken') // Django CSRF token is crucial for POST requests
            },
            body: JSON.stringify(graphData)
        })
            .then(response => response.json())
            .then(data => {
                console.log('Success:', data);
                alert(data.message);
            })
            .catch((error) => {
                console.error('Error:', error);
                alert('Error saving graph data.');
            });
    });

    // Clear Graph button handler
    document.getElementById('clearGraphBtn').addEventListener('click', function () {
        graph.clear();
        canvas.draw(true, true);
        alert("Graph cleared!");
    });

    // Helper function to get CSRF token (required for Django POST requests)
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

    // Render the graph initially
    canvas.draw(true, true);
    // You might also want to start the graph's execution loop if your nodes are dynamic:
    // graph.start();
});
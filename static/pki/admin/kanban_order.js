(function () {
    function initializeKanbanOrdering() {
        const fieldId = 'id_kanban';
        const selectedBox = document.getElementById(fieldId + '_to');
        const chosenPanel = document.getElementById(fieldId + '_selector_chosen');
        const clearAll = document.getElementById(fieldId + '_remove_all');
        if (!selectedBox || !chosenPanel || !clearAll || !window.SelectBox) return;

        const selectedFilter = document.getElementById(fieldId + '_selected_input');
        const toolbar = document.createElement('div');
        toolbar.className = 'kanban-order-toolbar';
        toolbar.style.display = 'flex';
        toolbar.style.alignItems = 'center';
        toolbar.style.justifyContent = 'space-between';
        toolbar.style.width = '100%';

        const controls = document.createElement('div');
        controls.className = 'kanban-order-controls';
        controls.style.display = 'flex';
        controls.style.gap = '8px';
        controls.style.marginLeft = 'auto';

        const moveUp = document.createElement('button');
        moveUp.type = 'button';
        moveUp.className = 'button';
        moveUp.textContent = '上移';

        const moveDown = document.createElement('button');
        moveDown.type = 'button';
        moveDown.className = 'button';
        moveDown.textContent = '下移';

        controls.append(moveUp, moveDown);
        chosenPanel.insertBefore(toolbar, clearAll);
        clearAll.style.margin = '0';
        toolbar.append(clearAll, controls);

        function clearFilter(selectedValues) {
            if (selectedFilter && selectedFilter.value) {
                selectedFilter.value = '';
                window.SelectBox.filter(selectedBox.id, '');
                Array.from(selectedBox.options).forEach(function (option) {
                    option.selected = selectedValues.has(option.value);
                });
            }
        }

        function saveVisibleOrderToWidget(selectedValues) {
            window.SelectBox.cache[selectedBox.id] = Array.from(selectedBox.options).map(function (option) {
                return { value: option.value, text: option.text, displayed: 1 };
            });
            window.SelectBox.redisplay(selectedBox.id);
            Array.from(selectedBox.options).forEach(function (option) {
                option.selected = selectedValues.has(option.value);
            });
            selectedBox.focus();
        }

        moveUp.addEventListener('click', function () {
            const selectedValues = new Set(Array.from(selectedBox.options)
                .filter(function (option) { return option.selected; })
                .map(function (option) { return option.value; }));
            clearFilter(selectedValues);
            const options = Array.from(selectedBox.options);
            for (let index = 1; index < options.length; index += 1) {
                if (options[index].selected && !options[index - 1].selected) {
                    selectedBox.insertBefore(options[index], options[index - 1]);
                    options[index - 1] = options[index];
                    options[index] = selectedBox.options[index];
                }
            }
            saveVisibleOrderToWidget(selectedValues);
        });

        moveDown.addEventListener('click', function () {
            const selectedValues = new Set(Array.from(selectedBox.options)
                .filter(function (option) { return option.selected; })
                .map(function (option) { return option.value; }));
            clearFilter(selectedValues);
            const options = Array.from(selectedBox.options);
            for (let index = options.length - 2; index >= 0; index -= 1) {
                if (options[index].selected && !options[index + 1].selected) {
                    selectedBox.insertBefore(options[index + 1], options[index]);
                    options[index + 1] = options[index];
                    options[index] = selectedBox.options[index];
                }
            }
            saveVisibleOrderToWidget(selectedValues);
        });
    }

    window.addEventListener('load', function () {
        window.setTimeout(initializeKanbanOrdering, 0);
    });
})();

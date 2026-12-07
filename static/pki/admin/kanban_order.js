(function () {
    function initializeKanbanOrdering() {
        const fieldId = 'id_kanban';
        const selectedBox = document.getElementById(fieldId + '_to');
        const chosenPanel = document.getElementById(fieldId + '_selector_chosen');
        if (!selectedBox || !chosenPanel || !window.SelectBox) return;

        const selectedFilter = document.getElementById(fieldId + '_selected_input');
        const controls = document.createElement('div');
        controls.className = 'kanban-order-controls';
        controls.style.display = 'flex';
        controls.style.gap = '8px';
        controls.style.marginTop = '8px';

        const moveUp = document.createElement('button');
        moveUp.type = 'button';
        moveUp.className = 'button';
        moveUp.textContent = '上移';

        const moveDown = document.createElement('button');
        moveDown.type = 'button';
        moveDown.className = 'button';
        moveDown.textContent = '下移';

        controls.append(moveUp, moveDown);
        chosenPanel.appendChild(controls);

        function clearFilter() {
            if (selectedFilter && selectedFilter.value) {
                selectedFilter.value = '';
                window.SelectBox.filter(selectedBox.id, '');
            }
        }

        function saveVisibleOrderToWidget() {
            window.SelectBox.cache[selectedBox.id] = Array.from(selectedBox.options).map(function (option) {
                return { value: option.value, text: option.text, displayed: 1 };
            });
            window.SelectBox.redisplay(selectedBox.id);
        }

        moveUp.addEventListener('click', function () {
            clearFilter();
            const options = Array.from(selectedBox.options);
            for (let index = 1; index < options.length; index += 1) {
                if (options[index].selected && !options[index - 1].selected) {
                    selectedBox.insertBefore(options[index], options[index - 1]);
                    options[index - 1] = options[index];
                    options[index] = selectedBox.options[index];
                }
            }
            saveVisibleOrderToWidget();
        });

        moveDown.addEventListener('click', function () {
            clearFilter();
            const options = Array.from(selectedBox.options);
            for (let index = options.length - 2; index >= 0; index -= 1) {
                if (options[index].selected && !options[index + 1].selected) {
                    selectedBox.insertBefore(options[index + 1], options[index]);
                    options[index + 1] = options[index];
                    options[index] = selectedBox.options[index];
                }
            }
            saveVisibleOrderToWidget();
        });
    }

    window.addEventListener('load', initializeKanbanOrdering);
})();

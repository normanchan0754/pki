function renderModelInfo(item, body, image) {

    if (!item) {
        return;
    }

    const styleText =
        item.style_text || "";

    const similarText =
        item.Similar_text || "";


    // 清除舊圖片
    if (image) {
        image.innerHTML = "";
    }


    // 型號資料
    body.innerHTML = `

        <div class="model-info-row">

            <div class="model-info-label">
                STYLE_TEXT
            </div>

            <div class="model-info-value">
                ${styleText}
            </div>

        </div>

        <div class="model-info-row">

            <div class="model-info-label">
                Similar_text
            </div>

            <div class="model-info-value">
                ${similarText}
            </div>

        </div>

    `;


    // 型號圖片
    if (image && item.photo) {

        image.innerHTML = "";

        const img =
            document.createElement("img");

        img.src =
            "/media/" + item.photo;

        img.alt =
            item.style_text || "";

        img.onerror = function () {

            image.innerHTML =
                "<div class='text-muted'>" +
                "圖片不存在" +
                "</div>";
        };

        image.appendChild(img);
    }


}
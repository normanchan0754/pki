import cv2
import numpy as np
import uuid
import codecs
from PIL import Image, ImageDraw, ImageFont
# import matplotlib.pyplot as plt
# import ezdxf

def getauuid():

    myuuid = uuid.uuid4()
    myuuidStr = str(myuuid)
    return myuuidStr

def custom_filename(instance, filename):
    # 获取文件扩展名
    ext = os.path.splitext(filename)[1]
    # 修改文件名为当前时间戳
    new_filename = str(int(time.time())) + ext
    # 返回新的文件名
    return new_filename
def NewJPG():
    image = Image.new("RGB",(500,500))
    #image.save('cover/' + getauuid() + '.jpg')
    return image
def cap1stframe(video_path,cover_path,title,desc):  #return frame
    cap = cv2.VideoCapture(video_path)
    # EAG=cv2.imread("upload\EAG.png")
    shadow_offset = 2  # 阴影偏移量
    shadow_color = (0, 0, 0)  # 黑色阴影
    if not cap.isOpened():
        print("無法打開視頻文件")
        exit()
    # 获取第一帧
    # 空白圖片
    # text_image=np.zeros((200,600,3),dtype=np.uint8)
    # cv2.resize(text_image,'試試看'............)
    # frame 疊加文字圖像
    # frame[100:300,100:700]=text_image
    ret, frame = cap.read()
    # 保存第一帧为图片
    #title=codecs.encode('好好啊','utf-8')
    # desc=codecs.encode(desc,'utf-8')
    # frame[0:261, 0:327] = EAG
    # frame = cv2.addWeighted(frame, 0.8, EAG, 0.2, 0)
    frame = cv2.resize(frame, (540,780),interpolation=cv2.INTER_LINEAR)


    img = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    img = Image.fromarray(img)
    draw = ImageDraw.Draw(img)
    # simhei.ttf 是字体，你如果没有字体，需要下载

    font = ImageFont.truetype("simsun.ttc", 80, encoding="utf-8")
    draw.text((400, 50), 'PKI', (255, 148, 0), font=font)
    draw.text((48, 200), title, (255, 148, 0), font=font,stroke_width=5,stroke_fill='black')
    draw.text((48, 300), desc, (255, 148, 0), font=font,stroke_width=5,stroke_fill='black')


    img = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)

    # cv2.putText(frame, 'PKI', (350, 100), cv2.FONT_HERSHEY_COMPLEX, 3, (0, 166, 255), 8)
    # cv2.putText(frame, title, (50, 300), cv2.FONT_HERSHEY_COMPLEX, 2, (0, 255, 0), 8)
    # cv2.putText(frame, desc, (50, 500), cv2.FONT_HERSHEY_COMPLEX, 2, (0, 255, 0), 8)

    cv2.imwrite(cover_path, img)
    # 释放资源
    cap.release()
    return img


 # cv2.FONT_ITALIC：斜体字的标志
 # cv2.FONT_HERSHEY_PLAIN：小尺寸无衬线字体
 # cv2.FONT_HERSHEY_SIMPLEX：正常大小的无衬线字体
 # cv2.FONT_HERSHEY_DUPLEX：正常大小的无衬线字体（比FONT_HERSHEY_SIMPLEX更复杂）
 # cv2.FONT_HERSHEY_COMPLEX：正常大小的衬线字体
 # cv2.FONT_HERSHEY_TRIPLEX：正常大小的衬线字体（比FONT_HERSHEY_COMPLEX更复杂）
 # cv2.FONT_HERSHEY_SCRIPT_SIMPLEX：手写体字体
 # cv2.FONT_HERSHEY_SCRIPT_COMPLEX（比FONT_HERSHEY_SCRIPT_SIMPLEX的更复杂）
# thickness：字体粗细，默认为1；
#
# lineType：线条类型，默认为cv2.LINE_AA；

def image_add_text(img_path, text, left, top, text_color=(255, 0, 0), text_size=13):
    img = Image.open(img_path)
    # 创建一个可以在给定图像上绘图的对象
    draw = ImageDraw.Draw(img)
    # 字体的格式 这里的SimHei.ttf需要有这个字体
    fontStyle = ImageFont.truetype("SimHei.ttf", text_size, encoding="utf-8")
    # 绘制文本
    draw.text((left, top), text, text_color, font=fontStyle)
    return img

def picAddText(img_path,title):
    # 各参数依次是：照片/添加的文字/左上角坐标/字体/字体大小/颜色/字体粗细
    #, (50, 150), cv2.FONT_HERSHEY_COMPLEX, 5, (0, 255, 0), 12
    img = cv2.imread(img_path)
    # 在图片上添加文字信息
    cv2.putText(img, title, (10, 150), cv2.FONT_HERSHEY_COMPLEX, 0.8, (0, 255, 0), 2)
    #cv2.putText(img, desc, (50, 150), cv2.FONT_HERSHEY_COMPLEX, 0.3, (0, 255, 0), 1, cv2.LINE_AA)
    # cv2.putText(img, title, (200, 300), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 1, cv2.LINE_AA)
    # # 显示图片
    # cv2.imshow("add_text", bk_img)
    # cv2.waitKey()
    # # 保存图片
    #cv2.imwrite(img_path, img)
    return img

def pic_resize_AddText(img_path,w,h,title):
    # 各参数依次是：照片/添加的文字/左上角坐标/字体/字体大小/颜色/字体粗细
    #, (50, 150), cv2.FONT_HERSHEY_COMPLEX, 5, (0, 255, 0), 12

    img = cv2.imread(img_path)
    img=cv2.resize(img, (w, h), interpolation=cv2.INTER_LINEAR)   #cv2.INTER_AREA
    ##cv2.resize(src, dsize, dst=None, fx=None, fy=None, interpolation=None)
    ##dsize：输出图像的大小。如果该参数为 0，表示缩放之后的大小需要通过公式计算，dsize = Size(round(fx*src.cols),round(fy*src.rows))。其中 fx 与 fy 是图像 Width 方向和 Height 方向的缩放比例。
    # 在图片上添加文字信息
    cv2.putText(img, title, (10, h/5), cv2.FONT_HERSHEY_COMPLEX, 0.8, (0, 255, 0), 2)
    #cv2.imwrite('D:\ABC.JPG', img)
    return img


def creat_svg(filepath):
    # 加载图像
    print(filepath)
    image = cv2.imread(filepath)


    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    # 使用 Canny 算法进行边缘检测
    edges = cv2.Canny(gray, 50, 150)
    # # 直线拟合
    # lines = cv2.HoughLines(edges, 1, np.pi / 180, 200)
    # 绘制直线
    # for line in lines:
    #     rho, theta = line[0]
    #     a = np.cos(theta)
    #     b = np.sin(theta)
    #     x0 = a * rho
    #     y0 = b * rho
    #     x1 = int(x0 + 1000 * (-b))
    #     y1 = int(y0 + 1000 * (a))
    #     x2 = int(x0 - 1000 * (-b))
    #     y2 = int(y0 - 1000 * (a))
    #     cv2.line(image, (x1, y1), (x2, y2), (0, 0, 255), 2)

    # 轮廓提取
    contours = measure.find_contours(edges, 0.8)

    # 创建SVG文件
    dwg = Drawing('output.svg', profile='tiny')

    # 绘制轮廓
    for contour in contours:
        points = np.round(contour).astype(int)
    dwg.add(dwg.polyline(points=points.flatten(), fill='none', stroke='black'))

    # 保存SVG文件
    dwg.save()

    return


def image_to_dxf(image_path, dxf_path):

    # 读取图像
    image = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)

    #图像反转
    flipped_image = cv2.flip(image, -1)
    flipped_image2 = cv2.flip(flipped_image, 1)

    if image is None:
        raise ValueError("无法读取图像文件")

    # image[image < 50] = 0

    blurred = cv2.GaussianBlur(flipped_image2, (3, 3), 0)
    # 使用阈值处理来二值化图像（如果需要进一步处理）
    _, thresholded = cv2.threshold(blurred, 211, 255, cv2.THRESH_BINARY)

    # 使用Canny边缘检测算法提取边缘
    edges = cv2.Canny(thresholded, 3, 20,apertureSize=7,L2gradient=True)

    # 找到轮廓

    # 简单找到轮廓点 这个文件相对小
    # contours, _ = cv2.findContours(edges, cv2.RETR_LIST ,cv2.CHAIN_APPROX_SIMPLE)

    # cv2.CHAIN_APPROX_NONE找到所有轮廓点  这个文件相对较大
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    # 创建新的DXF文档
    doc = ezdxf.new()
    msp = doc.modelspace()

    # 遍历轮廓并添加到DXF文件中
    for contour in contours:
        # 将轮廓的ndarray转换为列表的列表（每个子列表是一个(x, y)坐标对）
        points = contour.reshape(-1, 2).tolist()
        msp.add_polyline2d(points)

        # 保存DXF文件
    doc.saveas(dxf_path)


# 调用函数
#jpg png 都可以


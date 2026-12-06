# -*- encoding=utf-8 -*-

# 导入包
import os
import numpy as np
import cv2
from functools import reduce
from PIL import Image
import hashlib

# img1='D:\\1.JPG'
# img2='D:\\1.JPG'
# print(ORB_img_similarity(img1,img2))

# 计算两个图片相似度函数ORB算法
def ORB_img_similarity(img1_path, img2_path):
    """
    :param img1_path: 图片1路径
    :param img2_path: 图片2路径
    :return: 图片相似度
    """
    try:
        # 读取图片
        img1 = cv2.imread(img1_path, cv2.IMREAD_GRAYSCALE)
        img2 = cv2.imread(img2_path, cv2.IMREAD_GRAYSCALE)

        # 初始化ORB检测器
        orb = cv2.ORB_create()
        kp1, des1 = orb.detectAndCompute(img1, None)
        kp2, des2 = orb.detectAndCompute(img2, None)

        # 提取并计算特征点
        bf = cv2.BFMatcher(cv2.NORM_HAMMING)
        # knn筛选结果
        matches = bf.knnMatch(des1, trainDescriptors=des2, k=2)

        # 查看最大匹配点数目
        good = [m for (m, n) in matches if m.distance < 0.75 * n.distance]
        similary = len(good) / len(matches)
        return similary

    except:
        return '0'

def aHash(img):
    # 均值哈希算法
    # 缩放为8*8
    img = cv2.resize(img, (8, 8))
    # 转换为灰度图
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    # s为像素和初值为0，hash_str为hash值初值为''
    s = 0
    hash_str = ''
    # 遍历累加求像素和
    for i in range(8):
        for j in range(8):
            s = s+gray[i, j]
    # 求平均灰度
    avg = s/64
    # 灰度大于平均值为1相反为0生成图片的hash值
    for i in range(8):
        for j in range(8):
            if gray[i, j] > avg:
                hash_str = hash_str+'1'
            else:
                hash_str = hash_str+'0'
    return hash_str


# 计算图片的局部哈希值--pHash
def pHash(img):
    # 感知哈希算法
    # 缩放32*32
    img = cv2.imread(img)
    img = cv2.resize(img, (32, 32))  # , interpolation=cv2.INTER_CUBIC
    # 转换为灰度图
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    # 将灰度图转为浮点型，再进行dct变换
    dct = cv2.dct(np.float32(gray))
    # opencv实现的掩码操作
    dct_roi = dct[0:8, 0:8]

    hash = []
    avreage = np.mean(dct_roi)
    for i in range(dct_roi.shape[0]):
        for j in range(dct_roi.shape[1]):
            if dct_roi[i, j] > avreage:
                hash.append(1)
            else:
                hash.append(0)
    return hash

# def phash(img):
#     """
#     :param img: 图片
#     :return: 返回图片的局部hash值
#     """
#     img = img.resize((8, 8), Image.ANTIALIAS).convert('L')
#     avg = reduce(lambda x, y: x + y, img.getdata()) / 64.
#     hash_value = reduce(lambda x, y: x | (y[1] << y[0]), enumerate(map(lambda i: 0 if i < avg else 1, img.getdata())),
#                         0)
#     return hash_value
# 计算两个图片相似度函数局部敏感哈希算法
def phash_img_similarity(img1_path, img2_path):
    """
    :param img1_path: 图片1路径
    :param img2_path: 图片2路径
    :return: 图片相似度
    """
    # 读取图片
    img1 = Image.open(img1_path)
    img2 = Image.open(img2_path)

    # 计算汉明距离
    distance = bin(phash(img1) ^ phash(img2)).count('1')
    similary = 1 - distance / max(len(bin(phash(img1))), len(bin(phash(img1))))
    return similary

# 直方图计算图片相似度算法
def make_regalur_image(img, size=(256, 256)):
    """我们有必要把所有的图片都统一到特别的规格，在这里我选择是的256x256的分辨率。"""
    return img.resize(size).convert('RGB')
def hist_similar(lh, rh):
    assert len(lh) == len(rh)
    return sum(1 - (0 if l == r else float(abs(l - r)) / max(l, r)) for l, r in zip(lh, rh)) / len(lh)
def calc_similar(li, ri):
    return sum(hist_similar(l.histogram(), r.histogram()) for l, r in zip(split_image(li), split_image(ri))) / 16.0
def calc_similar_by_path(lf, rf):
    li, ri = make_regalur_image(Image.open(lf)), make_regalur_image(Image.open(rf))
    return calc_similar(li, ri)
def split_image(img, part_size=(64, 64)):
    w, h = img.size
    pw, ph = part_size
    assert w % pw == h % ph == 0
    return [img.crop((i, j, i + pw, j + ph)).copy() for i in range(0, w, pw) \
            for j in range(0, h, ph)]

def dHash(img_path):
    # 差值哈希算法
    # 缩放8*8
    img = cv2.imread(img_path)
    img = cv2.resize(img, (9, 8),interpolation=cv2.INTER_LINEAR)
    # 转换灰度图
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    hash_str = ''
    # 每行前一个像素大于后一个像素为1，相反为0，生成哈希
    for i in range(8):
        for j in range(8):
            if gray[i, j] > gray[i, j+1]:
                hash_str = hash_str+'1'
            else:
                hash_str = hash_str+'0'
    print(hash_str)
    return hash_str


def CalcSha1(filepath):
    with open(filepath, 'rb') as f:
        sha1obj = hashlib.sha1()
        sha1obj.update(f.read())
        hash = sha1obj.hexdigest()
        print(hash)
        return hash

def CalcMD5(filepath):
    with open(filepath, 'rb') as f:
        md5obj = hashlib.md5()
        md5obj.update(f.read())
        hash = md5obj.hexdigest()
        print(hash)
        return hash
#重複相片
#定义一个函数，用于计算图片的哈希值：
def get_image_hash(image_path):
    with Image.open(image_path) as img:
        img = img.convert("L").resize((8, 8), Image.LANCZOS)
        avg_pixel = sum(list(img.getdata())) / 64
        hash_value = ''.join(map(lambda x: '1' if x > avg_pixel else '0', list(img.getdata())))
        print(hash_value)
        return hash_value

#cv2 的HASH
def calculate_hash(image_path):
    # 读取图片
    image = cv2.imread(image_path)
    # 转换为灰度图
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    # 计算直方图
    histogram = cv2.calcHist([gray], [0], None, [256], [0, 256])
    # 计算哈希值（例如，平均哈希）
    hash_value = cv2.avgHash(histogram)
    return hash_value

#LOOP PATH
def find_duplicate_polist(qs):   #比較文件是不是一樣

    # base_qs = Style_fty.objects.filter(season_text='FA24')
    # dict=find_duplicate_polist(base_qs)
    # df = pd.DataFrame(dict)
    # writer = pd.ExcelWriter('D:\\1.xlsx', engine='openpyxl')
    # df.to_excel(writer, sheet_name='detail', index=False)
    # writer.close()

    pklist=[]
    processed_hashes = set()
    for item in qs:
        if item.photo != '':
            # try:
                if os.path.exists(item.photo.path):
                    myfile = item.photo.path
                    image_hash = CalcMD5(myfile)  #不同的獲取HASH方法
                    pklist.append({"season_text": item.season_text, "style_text": item.style_text,
                                   "Similar_text": item.Similar_text,
                                   "basestyle_text": item.basestyle_text,
                                   "image_hash": image_hash})
                    # if image_hash in processed_hashes:
                    #     pklist.append({"season_text": item.season_text, "style_text": item.style_text,
                    #                    "Similar_text": item.Similar_text,
                    #                    "basestyle_text": item.basestyle_text,
                    #                    "image_hash": image_hash,
                    #                    "hashindex": list(processed_hashes).index(image_hash)})
                    # else:
                    #     processed_hashes.add(image_hash)
            # except:
            #     continue

    return pklist

def find_duplicate_images(folder_path, target_folder_path):
    image_paths = []

    for root, dirs, files in os.walk(folder_path):
        for file_name in files:
            if file_name.endswith('.png') or file_name.endswith('.jpg') or file_name.endswith('.jpeg'):
                image_paths.append(os.path.join(root, file_name))

    processed_hashes = set()
    duplicate_image_paths = set()
    duplicate_image_mapping = {}

    for image_path in image_paths:
        image_hash = get_image_hash(image_path)
        if image_hash in processed_hashes:
            duplicate_image_paths.add(image_path)
        else:
            processed_hashes.add(image_hash)

    for image_path in duplicate_image_paths:
        image_name = os.path.basename(image_path)
        target_path = os.path.join(target_folder_path, image_name)
        os.makedirs(target_folder_path, exist_ok=True)
        os.rename(image_path, target_path)
        duplicate_image_mapping[image_name] = image_name

    with open(os.path.join(target_folder_path, 'duplicate_mapping.txt'), 'w', encoding='utf-8') as f:
        for key, value in duplicate_image_mapping.items():
            f.write(f"{key} : {value}\n")
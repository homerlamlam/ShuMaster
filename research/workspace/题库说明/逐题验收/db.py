from grab import *
p=P('mirror.txt')
if not p.exists():
 h=requests.get('https://huggingface.co/api/datasets/HAL-9001/spider-databases',timeout=30).json()['sha']
 p.write_text('https://huggingface.co/datasets/HAL-9001/spider-databases/blob/'+h+'/spider_data.zip')
run([p.read_text()])

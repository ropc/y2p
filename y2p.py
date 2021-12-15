import os
import boto3
import youtube_dl as ytdl
from urllib.parse import urljoin
from typing import List
from jinja2 import Template


BASE_URL = os.getenv('S3_URL')

CONFIG = {
    'format': 'bestaudio/best',
    'outtmpl': './%(id)s.%(ext)s',
}

def main(youtube_urls: List[str]):
    
    with ytdl.YoutubeDL(CONFIG) as yt:
        info = yt.extract_info(youtube_urls[:1])
        audio_path = yt.prepare_filename(info)

    filename = f"{info['id']}.{info['ext']}"

    s3_client = boto3.client('s3')
    s3_client.upload_file(audio_path, 'ropc-y2p', filename)
    audio_url = urljoin(BASE_URL, filename)

    with open('podcast_template.xml') as f:
        template = Template('\n'.join(f.readlines()))

    rendered_template = template.render(url=audio_url, title=info['title'], description=info['description'])

    rss_filename = f"{info['id']}.rss"
    with open(rss_filename, 'w+') as f:
        f.write(rendered_template)

    rss_s3_path = urljoin('rss/', rss_filename)
    rss_url = urljoin(BASE_URL, rss_s3_path)
    s3_client.upload_file(rss_filename, 'ropc-y2p', rss_s3_path)

    print('uploaded audio to', audio_url)
    print('uploaded rss to', rss_url)

    # cleanup
    os.remove(rss_filename)
    os.remove(audio_path)

    return 0

if __name__ == "__main__":
    exit(main())

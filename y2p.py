import json
import os
import boto3
import yt_dlp as ytdl
from botocore.client import ClientError
from urllib.parse import urljoin
from typing import List, Mapping
from jinja2 import Template
from pydantic import BaseModel


PUBLIC_URL = os.getenv('PUBLIC_URL')
S3_BUCKET = os.getenv('S3_BUCKET')
S3_URL = f'https://{S3_BUCKET}.s3.amazonaws.com/'


CONFIG = {
    'format': 'bestaudio[ext=m4a]/bestaudio[ext=mp4]',
    'outtmpl': './%(id)s.%(ext)s',
    'postprocessors': [{
        # Embed metadata in video using ffmpeg.
        # ℹ️ See yt_dlp.postprocessor.FFmpegMetadataPP for the arguments it accepts
        'key': 'FFmpegMetadata',
        'add_chapters': True,
        'add_metadata': True,
    }],
}


class Item(BaseModel):
    youtube_url: str
    audio_s3_url: str


class Feed(BaseModel):
    channel_id: str
    items: Mapping[str, Item]

class Metadata(BaseModel):
    feeds: Mapping[str, Feed]


def exists_s3(s3_client, bucket: str, key: str):
    try:
        s3_client.head_object(Bucket=bucket, Key=key)
    except ClientError as e:
        return e.response.get('Error', {}).get('Code') != '404'
    return True

def main(youtube_urls: List[str], force=False):
    assert S3_URL is not None
    assert PUBLIC_URL is not None

    with ytdl.YoutubeDL(CONFIG) as yt:
        info = yt.extract_info(youtube_urls[0], download=False)
        audio_local_path = yt.prepare_filename(info)

        # figure out urls
        filename = f"{info['id']}.{info['ext']}"
        audio_s3_path = urljoin('audio/', filename)
        audio_s3_url = urljoin(S3_URL, audio_s3_path)
        audio_public_url = urljoin(PUBLIC_URL, audio_s3_path)

        rss_filename = f"{info['id']}.rss"
        rss_path = urljoin('rss/', rss_filename)
        rss_s3_url = urljoin(S3_URL, rss_path)
        rss_public_url = urljoin(PUBLIC_URL, rss_path)

        print(f'will upload {audio_s3_url} and use in {rss_public_url}')
        s3_client = boto3.client('s3')

        if not force and exists_s3(s3_client, S3_BUCKET, rss_path) and exists_s3(s3_client, S3_BUCKET, audio_s3_path):
            print(f'{rss_path} and {audio_s3_path} already exist in s3 bucket, nothing to upload')
            return 0

        yt.download(youtube_urls)

    s3_client.upload_file(audio_local_path, 'ropc-y2p', audio_s3_path)

    with open('podcast_template.xml') as f:
        template = Template('\n'.join(f.readlines()))

    rendered_template = template.render(
        audio_url=audio_public_url,
        title=info['title'],
        description=info['description'],
        channel_name=info['channel'],
        image_url=info['thumbnail'],
        youtube_url=info['webpage_url'],
        rss_url=rss_public_url,
    )

    with open(rss_filename, 'w+') as f:
        f.write(rendered_template)

    s3_client.upload_file(rss_filename, S3_BUCKET, rss_path)

    print('uploaded audio to', audio_s3_url)
    print('uploaded rss to', rss_s3_url)
    print('use rss feed at', rss_public_url)

    # cleanup
    os.remove(rss_filename)
    os.remove(audio_local_path)

    return 0

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument('urls', nargs='+')
    parser.add_argument('-f', '--force', action='store_true', default=False)
    args = parser.parse_args()

    exit(main(args.urls, force=args.force))

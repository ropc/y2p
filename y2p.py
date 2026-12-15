#!/usr/bin/env -S uv run --script
# /// script
# dependencies = [
#   "yt-dlp",
#   "Jinja2>=3.1.2,<4",
#   "pydantic>=1.8.2,<3",
#   "python-dotenv>=1.2.4",
# ]
# ///

from dataclasses import dataclass
import os
import yt_dlp
import datetime
from urllib.parse import urljoin
from typing import Iterator, List, Dict, Set, Tuple
from jinja2 import Environment, FileSystemLoader, select_autoescape
from pydantic import BaseModel


def build_yt_dlp_config(output_dir: str):
    return {
        'format': 'bestaudio[ext=m4a]',
        'outtmpl': os.path.join(output_dir, '%(id)s.%(ext)s'),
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
    audio_filename: str
    title: str
    upload_date: str  # this is formatted as YYYYMMDD
    channel_id: str
    thumbnail_url: str
    description: str
    duration: int

    @property
    def pub_date(self):
        date = datetime.datetime.strptime(self.upload_date, '%Y%m%d').replace(tzinfo=datetime.timezone.utc)
        return date.strftime('%a, %d %b %Y %X %z')

class Feed(BaseModel):
    channel_id: str
    channel_name: str
    channel_url: str
    items: Dict[str, Item]

    def __hash__(self) -> int:
        return self.channel_id.__hash__()

class Metadata(BaseModel):
    feeds: Dict[str, Feed]

@dataclass
class Channel:
    channel_id: str
    channel_name: str
    channel_url: str

@dataclass
class RenderableFeed(Channel):
    items: List[Item]
    
    @property
    def image_url(self):
        return self.items[0].thumbnail_url

    @classmethod
    def from_feed(cls, feed: Feed) -> 'RenderableFeed':
        return cls(
            channel_id=feed.channel_id,
            channel_name=feed.channel_name,
            channel_url=feed.channel_url,
            items=sorted(feed.items.values(), key=lambda x: x.upload_date, reverse=True),
        )


def generate_items(yt: yt_dlp.YoutubeDL, youtube_urls: List[str]) -> Iterator[Tuple[Item, Channel]]:
    for url in youtube_urls:
        info = yt.extract_info(url, download=False, process=True)
        entries = info.get('entries', [info])  # allow for playlists
        for entry in entries:
            item = Item(
                youtube_url=entry['original_url'],
                audio_filename=f"{entry['id']}.m4a",
                title=entry['title'],
                upload_date=entry['upload_date'],
                channel_id=entry['channel_id'],
                thumbnail_url=entry['thumbnail'],
                description=entry['description'],
                duration=entry['duration'],
            )

            channel = Channel(
                channel_id=entry['channel_id'],
                channel_name=entry['channel'],
                channel_url=entry['channel_url'],
            )

            yield (item, channel)


def main(youtube_urls: List[str], metadata_store_path: str, output_dir: str, external_url: str):
    metadata = Metadata.parse_file(metadata_store_path) if os.path.exists(metadata_store_path) else Metadata(feeds={})

    dl_config = build_yt_dlp_config(os.path.join(output_dir, 'audio'))

    feeds_to_render: Set[Feed] = set()

    with yt_dlp.YoutubeDL(dl_config) as yt:
        filtered_download_urls = []    
        for (item, channel) in generate_items(yt, youtube_urls):
            feed = metadata.feeds.get(channel.channel_id)
            if not feed:
                feed = Feed(channel_id=channel.channel_id,
                            channel_name=channel.channel_name,
                            channel_url=channel.channel_url,
                            items={})
            metadata.feeds[channel.channel_id] = feed
            if item.youtube_url in feed.items:
                continue
            feed.items[item.youtube_url] = item
            filtered_download_urls.append(item.youtube_url)
            feeds_to_render.add(feed)

        if len(filtered_download_urls) > 0:
            yt.download(filtered_download_urls)

    if len(feeds_to_render) == 0:
        print('nothing to update')
        return

    jinja_env = Environment(
        loader=FileSystemLoader('./'),
        autoescape=select_autoescape(),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    def join_path(paths: List[str]):
        return os.path.join(*paths)
    jinja_env.filters['join_path'] = join_path
    template = jinja_env.get_template('podcast_template.xml')

    for feed in feeds_to_render:
        feed_filename = f'{feed.channel_id}.rss'
        rss_url = urljoin(external_url, feed_filename)
        rendered_template = template.render(
            feed=RenderableFeed.from_feed(feed),
            rss_url=rss_url,
            external_url=external_url,
        )
        with open(os.path.join(output_dir, feed_filename), 'w+') as f:
            f.write(rendered_template)

        print(f'updated rss feed for {feed.channel_name}: {rss_url}')

    with open(metadata_store_path, 'w+') as f:
        f.write(metadata.json())

    return 0

if __name__ == "__main__":
    import argparse
    from dotenv import load_dotenv

    load_dotenv()

    parser = argparse.ArgumentParser()
    parser.add_argument('--metadata-store-path',
                        default=os.getenv('METADATA_PATH'),
                        required=os.getenv('METADATA_PATH') is None)
    parser.add_argument('--output-dir',
                        default=os.getenv('OUTPUT_DIR'),
                        required=os.getenv('OUTPUT_DIR') is None)
    parser.add_argument('--external-url',
                        default=os.getenv('EXTERNAL_URL'),
                        required=os.getenv('EXTERNAL_URL') is None)
    parser.add_argument('urls', nargs='+')
    args = parser.parse_args()

    exit(main(args.urls, args.metadata_store_path, args.output_dir, args.external_url))

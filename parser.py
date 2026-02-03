
import random
from bs4 import BeautifulSoup
import pandas as pd
import time
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import TimeoutException
from tqdm import tqdm

NUM_USERS = 559 # there are max 559 users with [40; 500] watched films on the web-site 
# (when the parser collected 559 users, it couldn't collect anymore 
# and i had to stop it forced and correct NUM_USERS)
MIN_FILMS_PER_USER = 40
MAX_FILMS_PER_USER = 500
START_PAGE = 1
MAX_PAGES_FOR_USER = 50 # 20 films by the one diary page
OUTPUT_DIR = "films_dataset.csv"

class Parser:
    def __init__(self, use_selenium=True):
        self.base_url = "https://letterboxd.com"
        self.use_selenium = use_selenium
        self.driver = None
        self.request_count = 0
        self.last_request_time = time.time()
        
        if use_selenium:
            options = Options()
            options.add_argument("--headless")
            options.add_argument("--disable-gpu")
            options.add_argument("--no-sandbox")
            options.add_argument("--disable-dev-shm-usage")
            options.add_argument("--disable-blink-features=AutomationControlled")
            options.add_experimental_option("excludeSwitches", ["enable-automation"])
            options.add_experimental_option("useAutomationExtension", False)
            
            user_agents = [
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
            ]
            options.add_argument(f"user-agent={random.choice(user_agents)}")
            
            self.driver = webdriver.Chrome(options=options)
            
            self.driver.execute_cdp_cmd("Network.setUserAgentOverride", {
                "userAgent": random.choice(user_agents)
            })
            self.driver.execute_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
    
    def __del__(self):
        if self.driver:
            self.driver.quit()
    
    def _adaptive_sleep(self):
        self.request_count += 1
        
        base_delay = random.uniform(2, 4)
        
        if self.request_count % 10 == 0:
            extra_delay = random.uniform(5, 10)
            print(f"Pause after {self.request_count} requests {extra_delay:.1f}s")
            time.sleep(extra_delay)
        
        if self.request_count % 50 == 0:
            long_delay = random.uniform(30, 60)
            print(f"Long pause {long_delay:.1f}s")
            time.sleep(long_delay)
        
        time.sleep(base_delay)
    
    def get_page_source(self, url, wait_css, timeout):
        max_retries = 3
        
        for attempt in range(max_retries):
            try:
                self.driver.get(url)
                
                if "429" in self.driver.title or "Too Many Requests" in self.driver.page_source:
                    if attempt < max_retries - 1:
                        wait_time = (2 ** attempt) * 30 + random.uniform(10, 30)
                        print(f"429 error. Waiting {wait_time:.0f}s (attempt {attempt+1}/{max_retries})")
                        time.sleep(wait_time)
                        continue
                    else:
                        print(f"Got 429 error for url {url}")
                        return None
                
                try:
                    WebDriverWait(self.driver, timeout).until(
                        EC.presence_of_element_located((By.CSS_SELECTOR, wait_css))
                    )
                except TimeoutException:
                    print(f"Timeout waiting for {wait_css}")
                
                self._adaptive_sleep()
                return self.driver.page_source
                
            except Exception as e:
                print(f"Error: {e}")
                if attempt < max_retries - 1:
                    time.sleep(random.uniform(5, 10))
                    continue
                return None
        
        return None
    
    def get_popular_users(self, num_users, min_films, max_films, start_page):
        users = []
        page = start_page
        max_pages = start_page + 12000
        
        with tqdm(total=num_users, desc="Collecting users") as pbar:
            while len(users) < num_users and page <= max_pages:
                
                url = (f"{self.base_url}/members/popular/this/all-time/" 
                       if page == 1 
                       else f"{self.base_url}/members/popular/this/all-time/page/{page}/")
                
                html = self.get_page_source(url, wait_css="table tbody tr", timeout=25)
                
                if not html:
                    print("Failed to load html-page for {url}")
                    time.sleep(30)
                    continue
                
                soup = BeautifulSoup(html, "html.parser")
                table = soup.select_one("table")
                
                if not table:
                    print("Users table not found")
                    break
                
                rows = table.select("tbody tr")
                added = 0
                
                for row in rows:
                    try:
                        member_td = row.select_one("td.col-member")
                        watched_td = row.select_one("td.col-watched")
                        
                        if not member_td or not watched_td:
                            continue
                        
                        name_link = member_td.select_one("a.name")
                        if not name_link:
                            continue
                        
                        username = name_link["href"].strip("/")
                        watched_text = watched_td.get_text(strip=True).replace(",", "")
                        
                        try:
                            num_films = int(watched_text)
                        except ValueError:
                            continue
                        
                        if min_films <= num_films <= max_films and username not in users:
                            users.append(username)
                            added += 1
                            pbar.update(1)
                            
                            if len(users) >= num_users:
                                break
                    
                    except Exception as e:
                        continue
                
                if len(users) >= num_users:
                    break
                
                page += 1
        
        print(f"Successfully collected {len(users)} users")
        return users
    
    def parse_user_interactions(self, username, max_pages=5):
        interactions = []
        
        print(f"Parsing user {username}")
        
        diary_data = self.parse_diary(username, max_pages)
        interactions.extend(diary_data)
        return pd.DataFrame(interactions)
    
    def parse_diary(self, username, max_pages):
        interactions = []
        page = 1
        
        while True:
            if max_pages and page > max_pages:
                break
            
            if page == 1:
                url = f"{self.base_url}/{username}/films/diary/"
            else:
                url = f"{self.base_url}/{username}/films/diary/page/{page}/"
            
            html = self.get_page_source(url, wait_css="table.diary-table tr.diary-entry-row", timeout=25)
            soup = BeautifulSoup(html, "html.parser")
            table = soup.find("table", class_="diary-table")
            
            if not table:
                print(f"User table not found at {page}")
                break
            
            entries = table.find_all("tr", class_="diary-entry-row")
            
            if not entries:
                print(f"User information not found at {page}")
                break
            
            parsed_count = 0
            
            for entry in entries:
                try:
                    viewing_id = entry.get("data-viewing-id", "")
                    
                    timestamp = None
                    daydate_link = entry.find("a", class_="daydate")
                    if daydate_link and daydate_link.get("href"):
                        # href="/username/diary/films/for/2026/01/07/"
                        parts = daydate_link["href"].strip("/").split("/")
                        if "for" in parts:
                            for_index = parts.index("for")
                            if len(parts) > for_index + 3:
                                year = parts[for_index + 1]
                                month = parts[for_index + 2]
                                day = parts[for_index + 3]
                                timestamp = f"{year}-{month.zfill(2)}-{day.zfill(2)}"
                    
                    production_td = entry.find("td", class_="col-production")
                    if not production_td:
                        continue
                    
                    react_div = production_td.select_one("div.react-component[data-film-id]")
                    
                    film_id = ""
                    film_slug = ""
                    film_name = ""
                    
                    if react_div:
                        film_id = react_div.get("data-film-id", "")
                        film_slug = react_div.get("data-item-slug", "")
                        film_name = react_div.get("data-item-name", "")
                    
                    if not film_name:
                        h2 = production_td.find("h2", class_="name")
                        if h2:
                            link = h2.find("a")
                            if link:
                                film_name = link.get_text(strip=True)
                                if not film_slug and link.get("href"):
                                    film_slug = link["href"].strip("/")
                    
                    if not film_name:
                        img = production_td.find("img", class_="image")
                        if img and img.get("alt"):
                            alt_text = img["alt"]
                            if alt_text.startswith("Poster for "):
                                film_name = alt_text.replace("Poster for ", "")
                    
                    release_year = None
                    year_td = entry.find("td", class_="col-releaseyear")
                    if year_td:
                        year_span = year_td.find("span")
                        if year_span:
                            release_year = year_span.get_text(strip=True)
                    
                    rating = None
                    rating_td = entry.find("td", class_="col-rating")
                    if rating_td:
                        rating_span = rating_td.find("span", class_="rating")
                        if rating_span:
                            rating_class = rating_span.get("class", [])
                            for cls in rating_class:
                                if "rated-" in cls:
                                    try:
                                        rating = int(cls.replace("rated-", "")) / 2.0
                                    except:
                                        pass
                                    break
                    
                    liked = False
                    like_td = entry.find("td", class_="col-like")
                    if like_td:
                        has_icon = like_td.find("span", class_="has-icon")
                        if has_icon:
                            liked = True
                    
                    has_review = False
                    review_td = entry.find("td", class_="col-review")
                    if review_td:
                        review_link = review_td.find("a", class_="icon-review")
                        has_review = review_link is not None
                    
                    rewatch = False
                    rewatch_td = entry.find("td", class_="col-rewatch")
                    if rewatch_td:
                        rewatch = "icon-status-off" not in rewatch_td.get("class", [])
                    
                    interaction = {
                        "user_id": username,
                        "viewing_id": viewing_id,
                        "film_id": film_id or film_slug,
                        "film_slug": film_slug,
                        "film_name": film_name,
                        "release_year": release_year,
                        "rating": rating,
                        "timestamp": timestamp,
                        "interaction_type": "diary",
                        "liked": liked,
                        "has_review": has_review,
                        "rewatch": rewatch
                    }
                    
                    interactions.append(interaction)
                    parsed_count += 1
                    
                except Exception as e:
                    print(f"Failed to parse note in diary: {e}")
                    import traceback
                    traceback.print_exc()
                    continue
            
            if parsed_count == 0:
                break
            
            page += 1
            time.sleep(2)
        
        return interactions


def main():
    parser = Parser(use_selenium=True)
    
    users = parser.get_popular_users(
        num_users=NUM_USERS,
        min_films=MIN_FILMS_PER_USER,
        max_films=MAX_FILMS_PER_USER,
        start_page=START_PAGE
    )
    
    if not users:
        print("Failed to get users")
        return
    
    all_interactions = []
    
    for _, username in enumerate(tqdm(users, desc="Collecting users feedback"), 1):
        try:
            df = parser.parse_user_interactions(
                username, 
                max_pages=MAX_PAGES_FOR_USER
            )
            
            if df is not None and len(df) > 0:
                all_interactions.append(df)
            
        except Exception as e:
            print(f"Error {e} for user {username}")
            continue
    
    if all_interactions:
        df_final = pd.concat(all_interactions, ignore_index=True)
        
        before = len(df_final)
        df_final = df_final.drop_duplicates(subset=["user_id", "film_id", "timestamp"])
        after = len(df_final)
        
        if before != after:
            print(f"Deleted {before - after:,} duplicates")
        
        df_final.to_csv(OUTPUT_DIR, index=False)
        print("Film dataset has been saved")
    else:
        print("No data to save")


if __name__ == "__main__":
    main()
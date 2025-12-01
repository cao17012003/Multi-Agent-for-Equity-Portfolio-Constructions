import React, { useState, useEffect } from 'react';
import {
  View,
  Text,
  StyleSheet,
  ScrollView,
  TouchableOpacity,
  Linking,
} from 'react-native';
import { Card, Title, Paragraph, Chip, ActivityIndicator } from 'react-native-paper';
import Icon from 'react-native-vector-icons/MaterialIcons';
import * as Animatable from 'react-native-animatable';

import ApiService from '../services/ApiService';
import { NewsItem } from '../types';

export default function NewsScreen({ navigation }: any) {
  const [news, setNews] = useState<NewsItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [selectedTicker, setSelectedTicker] = useState('FPT');

  const tickers = ['FPT', 'CMG', 'ELC', 'DGW', 'PET', 'CTR', 'VGI', 'VMS', 'FOX', 'VTP'];

  useEffect(() => {
    loadNews(selectedTicker);
  }, [selectedTicker]);

  const loadNews = async (ticker: string) => {
    try {
      setLoading(true);
      const response = await ApiService.getNews(ticker);
      
      if (response.success && response.data) {
        setNews(response.data);
      }
    } catch (error) {
      console.error('Error loading news:', error);
    } finally {
      setLoading(false);
    }
  };

  const getSentimentColor = (sentiment: string) => {
    switch (sentiment) {
      case 'positive': return '#4CAF50';
      case 'negative': return '#F44336';
      default: return '#FF9800';
    }
  };

  const getSentimentIcon = (sentiment: string) => {
    switch (sentiment) {
      case 'positive': return 'trending-up';
      case 'negative': return 'trending-down';
      default: return 'trending-flat';
    }
  };

  const openNewsUrl = async (url: string) => {
    try {
      await Linking.openURL(url);
    } catch (error) {
      console.error('Error opening URL:', error);
    }
  };

  const renderNewsItem = (item: NewsItem, index: number) => (
    <Animatable.View 
      key={item.id}
      animation="fadeInUp" 
      delay={index * 100}
    >
      <Card style={styles.newsCard}>
        <Card.Content>
          <View style={styles.newsHeader}>
            <View style={styles.sentimentContainer}>
              <Icon 
                name={getSentimentIcon(item.sentiment)} 
                size={20} 
                color={getSentimentColor(item.sentiment)} 
              />
              <Chip 
                style={[styles.sentimentChip, { backgroundColor: getSentimentColor(item.sentiment) }]}
                textStyle={styles.chipText}
              >
                {item.sentiment}
              </Chip>
            </View>
            <Text style={styles.newsTime}>
              {new Date(item.publishedAt).toLocaleString('vi-VN')}
            </Text>
          </View>

          <Title style={styles.newsTitle}>{item.title}</Title>
          <Paragraph style={styles.newsSummary}>{item.summary}</Paragraph>

          <View style={styles.newsFooter}>
            <Text style={styles.newsSource}>{item.source}</Text>
            <TouchableOpacity
              style={styles.readMoreButton}
              onPress={() => openNewsUrl(item.url)}
            >
              <Text style={styles.readMoreText}>Đọc thêm</Text>
              <Icon name="open-in-new" size={16} color="#2196F3" />
            </TouchableOpacity>
          </View>

          {item.tickers && item.tickers.length > 0 && (
            <View style={styles.tickersContainer}>
              {item.tickers.map((ticker) => (
                <Chip 
                  key={ticker}
                  style={styles.tickerChip}
                  textStyle={styles.tickerText}
                >
                  {ticker}
                </Chip>
              ))}
            </View>
          )}
        </Card.Content>
      </Card>
    </Animatable.View>
  );

  return (
    <View style={styles.container}>
      {/* Ticker Selector */}
      <Animatable.View animation="fadeInDown" delay={100}>
        <Card style={styles.selectorCard}>
          <Card.Content>
            <Title style={styles.selectorTitle}>Tin tức theo mã</Title>
            <ScrollView 
              horizontal 
              showsHorizontalScrollIndicator={false}
              style={styles.tickerSelector}
            >
              {tickers.map((ticker) => (
                <TouchableOpacity
                  key={ticker}
                  style={[
                    styles.tickerButton,
                    selectedTicker === ticker && styles.tickerButtonActive
                  ]}
                  onPress={() => setSelectedTicker(ticker)}
                >
                  <Text style={[
                    styles.tickerButtonText,
                    selectedTicker === ticker && styles.tickerButtonTextActive
                  ]}>
                    {ticker}
                  </Text>
                </TouchableOpacity>
              ))}
            </ScrollView>
          </Card.Content>
        </Card>
      </Animatable.View>

      {/* News List */}
      <ScrollView style={styles.newsList}>
        {loading ? (
          <View style={styles.loadingContainer}>
            <ActivityIndicator size="large" color="#2196F3" />
            <Text style={styles.loadingText}>Đang tải tin tức...</Text>
          </View>
        ) : news.length > 0 ? (
          news.map((item, index) => renderNewsItem(item, index))
        ) : (
          <View style={styles.emptyState}>
            <Icon name="newspaper" size={48} color="#CCC" />
            <Text style={styles.emptyText}>Không có tin tức nào</Text>
            <Text style={styles.emptySubtext}>Thử chọn mã khác hoặc kiểm tra lại sau</Text>
          </View>
        )}
      </ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#F5F5F5',
  },
  selectorCard: {
    margin: 16,
    elevation: 4,
  },
  selectorTitle: {
    fontSize: 18,
    fontWeight: 'bold',
    marginBottom: 15,
  },
  tickerSelector: {
    flexDirection: 'row',
  },
  tickerButton: {
    paddingHorizontal: 16,
    paddingVertical: 8,
    marginRight: 10,
    borderRadius: 20,
    backgroundColor: '#E0E0E0',
  },
  tickerButtonActive: {
    backgroundColor: '#2196F3',
  },
  tickerButtonText: {
    fontSize: 14,
    fontWeight: '600',
    color: '#666',
  },
  tickerButtonTextActive: {
    color: 'white',
  },
  newsList: {
    flex: 1,
    paddingHorizontal: 16,
  },
  loadingContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    paddingVertical: 40,
  },
  loadingText: {
    marginTop: 10,
    fontSize: 16,
    color: '#666',
  },
  emptyState: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    paddingVertical: 40,
  },
  emptyText: {
    fontSize: 16,
    color: '#666',
    marginTop: 10,
  },
  emptySubtext: {
    fontSize: 12,
    color: '#999',
    marginTop: 5,
    textAlign: 'center',
  },
  newsCard: {
    marginBottom: 16,
    elevation: 4,
  },
  newsHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 10,
  },
  sentimentContainer: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  sentimentChip: {
    height: 24,
    marginLeft: 5,
  },
  chipText: {
    color: 'white',
    fontSize: 10,
    fontWeight: 'bold',
  },
  newsTime: {
    fontSize: 12,
    color: '#666',
  },
  newsTitle: {
    fontSize: 16,
    fontWeight: 'bold',
    marginBottom: 8,
    lineHeight: 22,
  },
  newsSummary: {
    fontSize: 14,
    lineHeight: 20,
    color: '#666',
    marginBottom: 10,
  },
  newsFooter: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 10,
  },
  newsSource: {
    fontSize: 12,
    color: '#999',
    fontStyle: 'italic',
  },
  readMoreButton: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  readMoreText: {
    fontSize: 12,
    color: '#2196F3',
    marginRight: 5,
  },
  tickersContainer: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    marginTop: 10,
  },
  tickerChip: {
    height: 24,
    marginRight: 8,
    marginBottom: 8,
    backgroundColor: '#E3F2FD',
  },
  tickerText: {
    fontSize: 10,
    color: '#2196F3',
    fontWeight: '600',
  },
});
